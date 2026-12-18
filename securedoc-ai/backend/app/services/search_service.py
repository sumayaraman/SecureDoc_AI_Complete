import json
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import exists, func, or_
from sqlalchemy.orm import Session

from app.models.entities import Document, DocumentEmbedding, Invoice, InvoiceItem

# Keep HuggingFace model cache on the workspace drive to avoid filling small system drives
_DEFAULT_HF_CACHE = str(Path(__file__).resolve().parents[2] / '.hf_cache')
os.environ.setdefault('HF_HOME', _DEFAULT_HF_CACHE)
os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')

_EMBEDDER: Any = None
_EMBEDDER_FAILED = False
_EMBEDDER_LOCK = threading.Lock()


def get_embedder() -> tuple[Any, str]:
    """Lazily load sentence-transformers all-MiniLM-L6-v2 singleton safely across worker threads."""
    global _EMBEDDER, _EMBEDDER_FAILED
    if _EMBEDDER is not None:
        return _EMBEDDER, 'all-MiniLM-L6-v2'
    if _EMBEDDER_FAILED:
        return None, 'hashed_ngram_fallback'
    with _EMBEDDER_LOCK:
        if _EMBEDDER is not None:
            return _EMBEDDER, 'all-MiniLM-L6-v2'
        if _EMBEDDER_FAILED:
            return None, 'hashed_ngram_fallback'
        try:
            from sentence_transformers import SentenceTransformer
            _EMBEDDER = SentenceTransformer('all-MiniLM-L6-v2')
            return _EMBEDDER, 'all-MiniLM-L6-v2'
        except Exception:
            _EMBEDDER_FAILED = True
            return None, 'hashed_ngram_fallback'


def _hashed_ngram_embed(texts: list[str], dim: int = 384) -> np.ndarray:
    """Deterministic L2-normalized character 3-gram projection fallback when transformer weights are unavailable."""
    mat = np.zeros((len(texts), dim), dtype=np.float32)
    for row_idx, txt in enumerate(texts):
        clean = ' '.join((txt or '').lower().split())
        if not clean:
            continue
        padded = f' {clean} '
        for i in range(max(1, len(padded) - 2)):
            gram = padded[i:i + 3]
            h = hash(gram)
            idx = abs(h) % dim
            sign = 1.0 if (h & 1) == 0 else -1.0
            mat[row_idx, idx] += sign
        norm = float(np.linalg.norm(mat[row_idx]))
        if norm > 0:
            mat[row_idx] /= norm
    return mat


def embed_texts(texts: list[str]) -> tuple[np.ndarray, str]:
    """Encode a batch of strings into L2-normalized vectors."""
    if not texts:
        return np.zeros((0, 384), dtype=np.float32), 'all-MiniLM-L6-v2'
    model, model_name = get_embedder()
    if model is not None:
        vecs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32), model_name
    return _hashed_ngram_embed(texts), model_name


def chunk_for_embedding(text: str, chunk_size: int = 800, overlap: int = 120, max_chunks: int = 30) -> list[str]:
    """Split extracted document text into compact overlapping chunks for semantic indexing."""
    clean = (text or '').strip()
    if not clean:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(clean) and len(chunks) < max_chunks:
        end = min(len(clean), start + chunk_size)
        chunks.append(clean[start:end])
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return chunks


def build_invoice_summary(doc: Document, inv: Invoice | None, items: list[InvoiceItem]) -> str:
    """Create a structured semantic summary string combining invoice fields and line items."""
    parts = [f"Document: {doc.filename}"]
    if inv:
        parts.extend([
            f"Invoice Number: {inv.invoice_number or 'N/A'}",
            f"Supplier: {inv.vendor_name or 'N/A'}",
            f"Customer: {inv.customer_name or 'N/A'}",
            f"Date: {inv.invoice_date or 'N/A'}",
            f"Status: {inv.status}",
            f"Total: {inv.total if inv.total is not None else 'N/A'} {inv.currency or ''}".strip(),
        ])
        if items:
            item_desc = '; '.join(f"{x.description} (qty {float(x.quantity)}, total {float(x.total)})" for x in items[:30])
            parts.append(f"Line Items: {item_desc}")
    return ' | '.join(parts)


def reindex_document(db: Session, document_id: int) -> int:
    """Rebuild semantic vector embeddings for a document's summary and extracted text chunks."""
    doc = db.get(Document, document_id)
    if not doc:
        return 0
    inv = db.query(Invoice).filter_by(document_id=doc.id).first()
    items = db.query(InvoiceItem).filter_by(invoice_id=inv.id).all() if inv else []

    texts_to_index: list[str] = [build_invoice_summary(doc, inv, items)]
    texts_to_index.extend(chunk_for_embedding(doc.extracted_text or ''))

    # Compute embeddings BEFORE opening a write transaction so slow model init never holds a SQLite lock
    vecs, model_name = embed_texts(texts_to_index) if texts_to_index else ([], 'all-MiniLM-L6-v2')

    db.query(DocumentEmbedding).filter_by(document_id=doc.id).delete()
    for idx, (chunk_str, vec) in enumerate(zip(texts_to_index, vecs)):
        db.add(DocumentEmbedding(
            organization_id=doc.organization_id,
            document_id=doc.id,
            invoice_id=inv.id if inv else None,
            chunk_index=idx,
            chunk_text=chunk_str[:2000],
            embedding_json=json.dumps([round(float(x), 6) for x in vec.tolist()]),
            model_name=model_name,
        ))
    db.commit()
    return len(texts_to_index)


def _apply_common_filters(
    query: Any,
    org_id: int,
    status: str | None = None,
    supplier: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> Any:
    """Apply organization, status, supplier, and date-range filters to a Document/Invoice query."""
    query = query.filter(Document.organization_id == org_id)
    if status:
        query = query.filter(func.coalesce(Invoice.status, Document.status) == status)
    if supplier:
        query = query.filter(Invoice.vendor_name.ilike(f'%{supplier.strip()}%'))
    if date_from:
        query = query.filter(Invoice.invoice_date >= date_from)
    if date_to:
        query = query.filter(Invoice.invoice_date <= date_to)
    return query


def _serialize_search_hit(doc: Document, inv: Invoice | None, score: float | None = None, snippet: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Format a Document + optional Invoice row into a unified search hit dictionary."""
    return {
        'id': inv.id if inv else doc.id,
        'invoice_id': inv.id if inv else None,
        'document_id': doc.id,
        'filename': doc.filename,
        'invoice_number': inv.invoice_number if inv else None,
        'supplier_name': inv.vendor_name if inv else None,
        'vendor': inv.vendor_name if inv else None,
        'customer_name': inv.customer_name if inv else None,
        'date': inv.invoice_date if inv else None,
        'invoice_date': inv.invoice_date if inv else None,
        'amount': float(inv.total) if inv and inv.total is not None else None,
        'total': float(inv.total) if inv and inv.total is not None else None,
        'currency': inv.currency if inv else None,
        'status': inv.status if inv else doc.status,
        'confidence': float(inv.confidence or 0) if inv else 0.0,
        'score': round(float(score), 4) if score is not None else None,
        'matched_snippet': snippet,
        'embedding_model': model,
        'created_at': (inv.created_at if inv else doc.created_at).isoformat(),
    }


def keyword_search(
    db: Session,
    org_id: int,
    q: str = '',
    status: str | None = None,
    supplier: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Search invoices and documents across invoice number, supplier, customer, line items, and extracted text."""
    query = db.query(Document, Invoice).outerjoin(Invoice, Invoice.document_id == Document.id)
    query = _apply_common_filters(query, org_id, status, supplier, date_from, date_to)

    term = (q or '').strip()
    if term:
        like_pat = f'%{term}%'
        item_match = exists().where(
            InvoiceItem.invoice_id == Invoice.id,
            InvoiceItem.description.ilike(like_pat)
        )
        query = query.filter(or_(
            Document.filename.ilike(like_pat),
            Document.extracted_text.ilike(like_pat),
            Invoice.invoice_number.ilike(like_pat),
            Invoice.vendor_name.ilike(like_pat),
            Invoice.customer_name.ilike(like_pat),
            item_match,
        ))

    rows = query.order_by(Document.created_at.desc()).limit(limit).all()
    results = []
    for doc, inv in rows:
        snippet = None
        if term and doc.extracted_text:
            pos = doc.extracted_text.lower().find(term.lower())
            if pos >= 0:
                start = max(0, pos - 60)
                end = min(len(doc.extracted_text), pos + 140)
                snippet = doc.extracted_text[start:end].replace('\n', ' ')
        results.append(_serialize_search_hit(doc, inv, score=1.0 if term else None, snippet=snippet))
    return results


def semantic_search(
    db: Session,
    org_id: int,
    q: str = '',
    status: str | None = None,
    supplier: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    top_k: int = 20,
) -> list[dict[str, Any]]:
    """Perform cosine-similarity search over stored document embeddings filtered by org and metadata."""
    term = (q or '').strip()
    if not term:
        return keyword_search(db, org_id, '', status, supplier, date_from, date_to, limit=top_k)

    query = db.query(Document, Invoice).outerjoin(Invoice, Invoice.document_id == Document.id)
    query = _apply_common_filters(query, org_id, status, supplier, date_from, date_to)
    candidates = query.all()
    if not candidates:
        return []

    cand_map = {doc.id: (doc, inv) for doc, inv in candidates}
    doc_ids = list(cand_map.keys())

    # Lazily backfill embeddings if a document has none yet
    indexed_ids = {
        row[0] for row in db.query(DocumentEmbedding.document_id).filter(
            DocumentEmbedding.document_id.in_(doc_ids)
        ).distinct().all()
    }
    for d_id in doc_ids:
        if d_id not in indexed_ids:
            reindex_document(db, d_id)

    emb_rows = db.query(DocumentEmbedding).filter(
        DocumentEmbedding.organization_id == org_id,
        DocumentEmbedding.document_id.in_(doc_ids)
    ).all()
    if not emb_rows:
        return []

    q_vecs, q_model = embed_texts([term])
    q_vec = q_vecs[0]

    best_per_doc: dict[int, tuple[float, str, str]] = {}
    for row in emb_rows:
        try:
            vec = np.asarray(json.loads(row.embedding_json), dtype=np.float32)
            if vec.shape != q_vec.shape:
                continue
            sim = float(np.dot(vec, q_vec))
        except Exception:
            continue
        prev = best_per_doc.get(row.document_id)
        if prev is None or sim > prev[0]:
            best_per_doc[row.document_id] = (sim, row.chunk_text, row.model_name)

    ranked = sorted(best_per_doc.items(), key=lambda kv: kv[1][0], reverse=True)[:top_k]
    results = []
    for doc_id, (sim, snippet, model_name) in ranked:
        doc, inv = cand_map[doc_id]
        results.append(_serialize_search_hit(doc, inv, score=sim, snippet=snippet[:240], model=model_name))
    return results

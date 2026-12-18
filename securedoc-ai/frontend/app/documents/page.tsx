'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Shell } from '../../components/shell';
import { Card, Badge } from '../../components/ui';
import { api, downloadBlob, reprocessDocument } from '../../lib/api';
import { FileText, UploadCloud, Clock3, CheckCircle2, AlertCircle, Download, RefreshCw } from 'lucide-react';

export default function Documents() {
  const [docs, setDocs] = useState<any[]>([]);
  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [reprocessingId, setReprocessingId] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState('');

  async function load() {
    setLoading(true);
    setErrorMsg('');
    try {
      const sp = new URLSearchParams();
      if (q.trim()) sp.set('q', q.trim());
      if (statusFilter) sp.set('status', statusFilter);
      const res = await api(`/documents?${sp.toString()}`);
      setDocs(res.items || []);
    } catch (err: any) {
      setErrorMsg(err.message || 'Failed to load documents');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [statusFilter]);

  async function handleReprocess(docId: number) {
    setReprocessingId(docId);
    try {
      await reprocessDocument(docId);
      setTimeout(load, 800);
    } catch (err: any) {
      setErrorMsg(err.message || 'Reprocess failed');
    } finally {
      setReprocessingId(null);
    }
  }

  const totalCount = docs.length;
  const processedCount = docs.filter(d => d.status === 'PROCESSED').length;
  const reviewCount = docs.filter(d => d.status === 'NEEDS_REVIEW' || d.status === 'DUPLICATE').length;
  const failedCount = docs.filter(d => d.status === 'FAILED').length;

  return (
    <Shell>
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm font-medium text-[#4ADE80]">Document repository</p>
          <h1 className="mt-1 text-2xl font-bold text-white">Documents</h1>
          <p className="mt-1 text-sm text-[#A7F3D0]">
            Live stored documents, processing status, downloads, and reprocessing.
          </p>
        </div>
        <Link
          href="/upload"
          className="inline-flex items-center rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
        >
          <UploadCloud size={16} className="mr-2" />
          Upload documents
        </Link>
      </div>

      <div className="mt-6 grid gap-4 sm:grid-cols-4">
        <Card className="p-5">
          <FileText className="text-[#4ADE80]" />
          <div className="mt-4 text-2xl font-bold text-white">{totalCount}</div>
          <p className="text-xs text-[#6EE7B7]/80">Total documents</p>
        </Card>
        <Card className="p-5">
          <CheckCircle2 className="text-[#22C55E]" />
          <div className="mt-4 text-2xl font-bold text-white">{processedCount}</div>
          <p className="text-xs text-[#6EE7B7]/80">Processed</p>
        </Card>
        <Card className="p-5">
          <Clock3 className="text-[#F59E0B]" />
          <div className="mt-4 text-2xl font-bold text-white">{reviewCount}</div>
          <p className="text-xs text-[#6EE7B7]/80">Needs review / Duplicate</p>
        </Card>
        <Card className="p-5">
          <AlertCircle className="text-[#EF4444]" />
          <div className="mt-4 text-2xl font-bold text-white">{failedCount}</div>
          <p className="text-xs text-[#6EE7B7]/80">Failed</p>
        </Card>
      </div>

      {errorMsg && (
        <div className="mt-4 rounded-xl border border-[#EF4444] bg-[#EF4444]/20 p-3 text-sm text-[#FCA5A5]">
          {errorMsg}
        </div>
      )}

      <Card className="mt-6 overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-[#22C55E]/35 p-4 sm:flex-row sm:items-center">
          <input
            value={q}
            onChange={e => setQ(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && load()}
            placeholder="Filter by filename..."
            className="flex-1 rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
          />
          <select
            value={statusFilter}
            onChange={e => setStatusFilter(e.target.value)}
            className="rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
          >
            <option value="">All statuses</option>
            <option value="QUEUED">QUEUED</option>
            <option value="PROCESSING">PROCESSING</option>
            <option value="PROCESSED">PROCESSED</option>
            <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
            <option value="DUPLICATE">DUPLICATE</option>
            <option value="UNSUPPORTED">UNSUPPORTED</option>
            <option value="FAILED">FAILED</option>
          </select>
          <button
            onClick={load}
            className="rounded-xl bg-[#22C55E] px-4 py-2 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
          >
            Filter
          </button>
        </div>

        <div className="divide-y divide-[#22C55E]/25">
          {loading ? (
            <div className="p-10 text-center text-sm text-[#A7F3D0]">Loading documents...</div>
          ) : docs.length === 0 ? (
            <div className="p-12 text-center text-sm text-[#A7F3D0]">
              No documents found.{' '}
              <Link href="/upload" className="font-semibold text-[#4ADE80] hover:underline">
                Upload a document
              </Link>
              .
            </div>
          ) : (
            docs.map(d => (
              <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center" key={d.id}>
                <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-[#22C55E]/50 bg-[#022C22]">
                  <FileText size={18} className="text-[#4ADE80]" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold text-white">{d.filename}</div>
                  <div className="mt-1 text-xs text-[#6EE7B7]/75">
                    {d.mime_type || 'Unknown MIME'} · Uploaded {new Date(d.created_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge
                    tone={
                      d.status === 'PROCESSED' || d.status === 'COMPLETED'
                        ? 'green'
                        : d.status === 'FAILED' || d.status === 'DUPLICATE'
                        ? 'red'
                        : d.status === 'NEEDS_REVIEW'
                        ? 'amber'
                        : d.status === 'PROCESSING'
                        ? 'blue'
                        : 'slate'
                    }
                  >
                    {d.status}
                  </Badge>
                  <button
                    onClick={() => downloadBlob(`/documents/${d.id}/download`, d.filename)}
                    className="inline-flex items-center gap-1 rounded-xl border border-[#22C55E] bg-transparent px-2.5 py-1.5 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                  >
                    <Download size={13} /> Download
                  </button>
                  <button
                    onClick={() => handleReprocess(d.id)}
                    disabled={reprocessingId === d.id}
                    className="inline-flex items-center gap-1 rounded-xl border border-[#22C55E] bg-transparent px-2.5 py-1.5 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#022C22] disabled:opacity-50"
                  >
                    <RefreshCw size={13} /> {reprocessingId === d.id ? 'Queuing...' : 'Reprocess'}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </Card>
    </Shell>
  );
}

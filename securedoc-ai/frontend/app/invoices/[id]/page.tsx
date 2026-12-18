'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { Shell } from '../../../components/shell';
import { Card, Badge } from '../../../components/ui';
import { api, downloadBlob } from '../../../lib/api';
import {
  ArrowLeft,
  CheckCircle2,
  AlertTriangle,
  Download,
  Save,
  ShieldAlert,
  Copy,
  Check,
  FileCode,
  ShieldCheck,
  UserCheck,
  Plus,
  Trash2,
  History,
} from 'lucide-react';

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [invoice, setInvoice] = useState<any>(null);
  const [editableItems, setEditableItems] = useState<any[]>([]);
  const [busy, setBusy] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; success: boolean } | null>(null);
  const [syncing, setSyncing] = useState<string | null>(null);
  const [syncMessage, setSyncMessage] = useState<{ text: string; success: boolean } | null>(null);
  const [activeErpModal, setActiveErpModal] = useState<string | null>(null);
  const [erpPayload, setErpPayload] = useState<any>(null);
  const [copiedPayload, setCopiedPayload] = useState(false);

  useEffect(() => {
    loadInvoice();
  }, [id]);

  async function loadInvoice() {
    try {
      const data = await api(`/invoices/${id}`);
      setInvoice(data);
      setEditableItems(data.items || []);
    } catch (err: any) {
      setFeedback({ text: err.message || 'Could not load invoice', success: false });
    } finally {
      setBusy(false);
    }
  }

  const updateField = (key: string, val: any) => {
    setInvoice((prev: any) => ({ ...prev, [key]: val === '' ? null : val }));
  };

  function updateLineItem(idx: number, key: string, val: any) {
    setEditableItems(prev =>
      prev.map((row, i) => {
        if (i !== idx) return row;
        const updated = { ...row, [key]: val };
        if (key === 'quantity' || key === 'unit_price') {
          const q = Number(updated.quantity || 0);
          const p = Number(updated.unit_price || 0);
          updated.total = Number((q * p).toFixed(2));
        }
        return updated;
      })
    );
  }

  function addLineItem() {
    setEditableItems(prev => [...prev, { description: 'New item', quantity: 1, unit_price: 0, total: 0 }]);
  }

  function removeLineItem(idx: number) {
    setEditableItems(prev => prev.filter((_, i) => i !== idx));
  }

  async function handleSave() {
    setSaving(true);
    setFeedback(null);
    try {
      const payload: Record<string, any> = {
        supplier_name: invoice.vendor,
        customer_name: invoice.customer_name,
        invoice_number: invoice.invoice_number,
        invoice_date: invoice.date,
        due_date: invoice.due_date,
        currency: invoice.currency,
        items: editableItems.map(it => ({
          id: it.id || null,
          description: String(it.description || 'Item'),
          quantity: Number(it.quantity || 0),
          unit_price: Number(it.unit_price || 0),
          total: Number(it.total || 0),
        })),
      };
      for (const numKey of ['subtotal', 'discount', 'tax', 'amount']) {
        const raw = invoice[numKey];
        if (raw !== null && raw !== undefined && raw !== '') {
          const targetKey = numKey === 'amount' ? 'total' : numKey;
          payload[targetKey] = Number(raw);
        }
      }
      const updated = await api(`/invoices/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      setInvoice(updated);
      setEditableItems(updated.items || []);
      setFeedback({ text: 'Corrections saved and validation re-run.', success: true });
    } catch (err: any) {
      setFeedback({ text: err.message || 'Failed to save changes', success: false });
    } finally {
      setSaving(false);
    }
  }

  async function handleReview(approved: boolean) {
    setFeedback(null);
    try {
      await api(`/invoices/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({ approved }),
      });
      await loadInvoice();
      setFeedback({ text: approved ? 'Invoice approved.' : 'Invoice re-opened for review.', success: true });
    } catch (err: any) {
      setFeedback({ text: err.message || 'Approval action failed', success: false });
    }
  }

  async function handleSyncErp(system: string) {
    setSyncing(system);
    setSyncMessage(null);
    try {
      const res = await api(`/invoices/${id}/sync-erp`, {
        method: 'POST',
        body: JSON.stringify({ erp_system: system }),
      });
      setSyncMessage({
        text: `Successfully synced with ${system.toUpperCase()} (Ref: ${res.reference_id})`,
        success: true,
      });
      await loadInvoice();
    } catch (err: any) {
      setSyncMessage({
        text: err.message || `Failed to sync with ${system.toUpperCase()}`,
        success: false,
      });
    } finally {
      setSyncing(null);
    }
  }

  async function handleViewErpPayload(system: string) {
    setActiveErpModal(system);
    setErpPayload(null);
    try {
      const res = await api(`/invoices/${id}/erp-payload?system=${system}`);
      setErpPayload(res.payload);
    } catch {
      setErpPayload({ error: 'Could not fetch ERP payload' });
    }
  }

  function handleCopyPayload() {
    if (erpPayload) {
      navigator.clipboard.writeText(JSON.stringify(erpPayload, null, 2));
      setCopiedPayload(true);
      setTimeout(() => setCopiedPayload(false), 2000);
    }
  }

  function handleDownloadPayload(system: string) {
    if (erpPayload) {
      const blob = new Blob([JSON.stringify(erpPayload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${system}_invoice_${invoice.invoice_number || id}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
    }
  }

  if (busy) {
    return (
      <Shell>
        <div className="py-20 text-center text-sm text-[#A7F3D0]">Loading invoice intelligence...</div>
      </Shell>
    );
  }

  if (!invoice) {
    return (
      <Shell>
        <div className="py-20 text-center text-[#A7F3D0]">Invoice not found.</div>
      </Shell>
    );
  }

  const isProcessed = invoice.status === 'PROCESSED';
  const workflow = invoice.workflow || {};
  const anomalies = invoice.anomalies || [];
  const erpSyncs = invoice.erp_syncs || [];
  const validationErrors: string[] = invoice.validation?.errors || invoice.review_reasons || [];
  const uncertainFields: string[] = invoice.uncertain_fields || [];
  const corrections: any[] = invoice.correction_history || [];

  return (
    <Shell>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          onClick={() => router.back()}
          className="flex items-center gap-2 text-sm font-semibold text-[#4ADE80] transition hover:text-white"
        >
          <ArrowLeft size={16} /> Back to invoices
        </button>
        <div className="flex flex-wrap items-center gap-2">
          {invoice.extraction_method && (
            <Badge tone="blue">Extractor: {invoice.extraction_method}</Badge>
          )}
          <Badge
            tone={
              invoice.status === 'PROCESSED' || invoice.status === 'COMPLETED'
                ? 'green'
                : invoice.status === 'DUPLICATE' || invoice.status === 'FAILED'
                ? 'red'
                : invoice.status === 'PROCESSING'
                ? 'blue'
                : 'amber'
            }
          >
            {invoice.status}
          </Badge>
          {workflow.approval_tier === 'AUTO_APPROVED' && <Badge tone="green">AUTO-APPROVED</Badge>}
          {workflow.approval_tier === 'MANAGER_REQUIRED' && <Badge tone="purple">MANAGER SIGN-OFF REQUIRED</Badge>}
        </div>
      </div>

      <div className="mt-4 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm font-medium text-[#4ADE80]">Invoice Review & Corrections</p>
          <h1 className="mt-1 text-2xl font-bold text-white">
            {invoice.invoice_number || 'Missing Invoice #'}
          </h1>
          <p className="mt-1 text-sm text-[#A7F3D0]">{invoice.filename || 'Document'}</p>
        </div>
      </div>

      {feedback && (
        <div
          className={`mt-4 rounded-xl border p-3 text-sm font-medium ${
            feedback.success
              ? 'border-[#22C55E] bg-[#052E16] text-[#4ADE80]'
              : 'border-[#EF4444] bg-[#EF4444]/20 text-[#FCA5A5]'
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        <div className="space-y-6">
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#22C55E]/35 bg-[#022C22] p-4">
              <span className="text-sm font-bold text-white">Original Document</span>
              <button
                onClick={() =>
                  downloadBlob(`/documents/${invoice.document_id}/download`, invoice.filename || 'invoice')
                }
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#4ADE80] transition hover:text-white"
              >
                <Download size={14} /> Download File
              </button>
            </div>
            <div className="grid min-h-[220px] place-items-center bg-[#022C22]/50 p-6 text-center text-sm text-[#A7F3D0]">
              <div>
                <p className="font-semibold text-white">{invoice.filename}</p>
                <p className="mt-1 text-xs text-[#6EE7B7]/80">Confidence: {Number(invoice.confidence || 0).toFixed(0)}%</p>
                <button
                  onClick={() =>
                    downloadBlob(`/documents/${invoice.document_id}/download`, invoice.filename || 'invoice')
                  }
                  className="mt-4 inline-flex items-center gap-2 rounded-xl bg-[#22C55E] px-4 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80]"
                >
                  <Download size={14} /> Download Original
                </button>
              </div>
            </div>
          </Card>

          <Card className="p-5">
            <h2 className="text-base font-bold text-white">Validation & Review Flags</h2>
            <div className="mt-4 flex items-start gap-3">
              {invoice.validation?.valid ? (
                <CheckCircle2 size={22} className="shrink-0 text-[#4ADE80]" />
              ) : (
                <AlertTriangle size={22} className="shrink-0 text-[#F59E0B]" />
              )}
              <div className="flex-1 space-y-2">
                <p className="text-sm font-bold text-white">
                  {invoice.validation?.valid ? 'All Validation Checks Passed' : 'Manual Review Required'}
                </p>
                {validationErrors.length > 0 ? (
                  <ul className="list-inside list-disc space-y-1 rounded-xl border border-[#F59E0B]/70 bg-[#022C22] p-3 text-xs text-[#FCD34D]">
                    {validationErrors.map((err, idx) => (
                      <li key={idx}>{err}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-[#A7F3D0]">{invoice.validation?.message || 'Validated successfully.'}</p>
                )}
                {uncertainFields.length > 0 && (
                  <div className="pt-1 text-xs text-[#D1FAE5]">
                    <span className="font-semibold">Uncertain / Missing Fields:</span>{' '}
                    {uncertainFields.map((f, i) => (
                      <span
                        key={i}
                        className="mr-1.5 mt-1 inline-block rounded border border-[#22C55E]/50 bg-[#022C22] px-2 py-0.5 font-mono text-[11px] text-[#4ADE80]"
                      >
                        {f}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {invoice.status === 'NEEDS_REVIEW' && (
                <button
                  onClick={() => handleReview(true)}
                  className="rounded-xl bg-[#22C55E] px-4 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80]"
                >
                  Approve Invoice
                </button>
              )}
              {invoice.status === 'PROCESSED' && (
                <button
                  onClick={() => handleReview(false)}
                  className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
                >
                  Re-open for Review
                </button>
              )}
            </div>
          </Card>

          {corrections.length > 0 && (
            <Card className="p-5">
              <div className="flex items-center gap-2">
                <History size={18} className="text-[#4ADE80]" />
                <h2 className="text-base font-bold text-white">Correction History</h2>
              </div>
              <div className="mt-3 max-h-48 space-y-2 overflow-y-auto">
                {corrections.map((c: any) => (
                  <div key={c.id} className="rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-3 text-xs">
                    <div className="mb-1 text-[11px] text-[#6EE7B7]/75">
                      {new Date(c.created_at).toLocaleString()}
                    </div>
                    <pre className="whitespace-pre-wrap font-mono text-[11px] text-[#D1FAE5]">
                      {JSON.stringify(c.changes)}
                    </pre>
                  </div>
                ))}
              </div>
            </Card>
          )}

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldAlert size={20} className="text-[#4ADE80]" />
                <h2 className="text-base font-bold text-white">Vendor Intelligence</h2>
              </div>
              <span className="text-xs text-[#6EE7B7]/80">{anomalies.length} alerts</span>
            </div>
            {anomalies.length === 0 ? (
              <div className="mt-3 flex items-center gap-2 rounded-xl border border-[#22C55E]/60 bg-[#022C22] p-3 text-xs text-[#A7F3D0]">
                <ShieldCheck size={18} className="shrink-0 text-[#4ADE80]" />
                <span>No vendor anomalies detected.</span>
              </div>
            ) : (
              <div className="mt-3 space-y-2">
                {anomalies.map((a: any, idx: number) => (
                  <div key={idx} className="rounded-xl border border-[#F59E0B]/70 bg-[#022C22] p-3 text-xs text-[#FCD34D]">
                    <p className="font-bold text-white">{a.title}</p>
                    <p className="mt-0.5">{a.description}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center gap-2">
              <UserCheck size={18} className="text-[#4ADE80]" />
              <h2 className="text-base font-bold text-white">Approval Tier</h2>
            </div>
            <p className="mt-2 text-xs text-[#A7F3D0]">
              <b className="text-white">{workflow.approval_tier || 'STANDARD'}</b> —{' '}
              {workflow.threshold_note || 'Standard review policy.'}
            </p>
          </Card>
        </div>

        <div className="space-y-6">
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-white">Extracted Invoice Fields</h2>
              <button
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#22C55E] px-4 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80] disabled:opacity-50"
              >
                <Save size={14} /> {saving ? 'Saving...' : 'Save & Re-validate'}
              </button>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {[
                ['invoice_number', 'Invoice Number'],
                ['vendor', 'Supplier Name'],
                ['customer_name', 'Customer Name'],
                ['date', 'Invoice Date'],
                ['due_date', 'Due Date'],
                ['currency', 'Currency'],
                ['subtotal', 'Subtotal'],
                ['discount', 'Discount'],
                ['tax', 'Tax / VAT'],
                ['amount', 'Grand Total'],
              ].map(([key, label]) => (
                <label key={key} className="text-xs">
                  <span className="mb-1 block font-medium text-[#A7F3D0]">{label}</span>
                  <input
                    type="text"
                    placeholder="Missing (null)"
                    value={invoice[key] ?? ''}
                    onChange={e => updateField(key, e.target.value)}
                    className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                  />
                </label>
              ))}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-white">Line Items ({editableItems.length})</h2>
              <button
                type="button"
                onClick={addLineItem}
                className="inline-flex items-center gap-1 rounded-xl border border-[#22C55E] bg-transparent px-3 py-1.5 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
              >
                <Plus size={14} /> Add Line Item
              </button>
            </div>

            {editableItems.length > 0 ? (
              <div className="mt-4 space-y-2">
                <div className="grid grid-cols-[1fr_70px_90px_90px_32px] gap-2 px-1 text-[11px] font-bold uppercase text-[#A7F3D0]">
                  <span>Description</span>
                  <span className="text-right">Qty</span>
                  <span className="text-right">Price</span>
                  <span className="text-right">Total</span>
                  <span />
                </div>
                {editableItems.map((item, idx) => (
                  <div key={idx} className="grid grid-cols-[1fr_70px_90px_90px_32px] items-center gap-2">
                    <input
                      value={item.description ?? ''}
                      onChange={e => updateLineItem(idx, 'description', e.target.value)}
                      className="rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-2.5 py-1.5 text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.quantity ?? 1}
                      onChange={e => updateLineItem(idx, 'quantity', e.target.value)}
                      className="rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-2 py-1.5 text-right text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.unit_price ?? 0}
                      onChange={e => updateLineItem(idx, 'unit_price', e.target.value)}
                      className="rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-2 py-1.5 text-right text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.total ?? 0}
                      onChange={e => updateLineItem(idx, 'total', e.target.value)}
                      className="rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-2 py-1.5 text-right text-xs font-semibold text-[#4ADE80] focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                    />
                    <button
                      type="button"
                      onClick={() => removeLineItem(idx)}
                      aria-label="Delete line item"
                      className="p-1.5 text-[#6EE7B7]/75 transition hover:text-[#EF4444]"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-xs text-[#6EE7B7]/75">No line items extracted. Add items manually if needed.</p>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-bold text-white">ERP & Accounting Sync</h2>
                <p className="mt-0.5 text-xs text-[#6EE7B7]/80">Export or push approved invoices</p>
              </div>
              <Badge tone="purple">ENTERPRISE ERP</Badge>
            </div>
            {syncMessage && (
              <div
                className={`mt-4 rounded-xl border p-3 text-xs font-medium ${
                  syncMessage.success
                    ? 'border-[#22C55E] bg-[#022C22] text-[#4ADE80]'
                    : 'border-[#EF4444] bg-[#EF4444]/20 text-[#FCA5A5]'
                }`}
              >
                {syncMessage.text}
              </div>
            )}
            <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              {[
                { name: 'QuickBooks', key: 'quickbooks' },
                { name: 'Xero', key: 'xero' },
                { name: 'SAP', key: 'sap' },
                { name: 'NetSuite', key: 'netsuite' },
              ].map(erp => (
                <div
                  key={erp.key}
                  className="flex flex-col justify-between rounded-xl border border-[#22C55E]/60 bg-[#022C22] p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-white">{erp.name}</span>
                    <button
                      onClick={() => handleViewErpPayload(erp.key)}
                      className="text-[11px] text-[#A7F3D0] transition hover:text-[#4ADE80]"
                      title="Inspect JSON Payload"
                    >
                      <FileCode size={14} />
                    </button>
                  </div>
                  <button
                    onClick={() => handleSyncErp(erp.key)}
                    disabled={syncing !== null || !isProcessed}
                    className="mt-3 w-full rounded-xl bg-[#22C55E] py-1.5 text-[11px] font-semibold text-black transition hover:bg-[#4ADE80] disabled:opacity-50"
                  >
                    {syncing === erp.key ? 'Syncing...' : '1-Click Sync'}
                  </button>
                </div>
              ))}
            </div>
            {erpSyncs.length > 0 && (
              <div className="mt-4 space-y-1.5 border-t border-[#22C55E]/35 pt-3">
                {erpSyncs.map((s: any) => (
                  <div
                    key={s.id}
                    className="flex items-center justify-between rounded-lg border border-[#22C55E]/40 bg-[#022C22] p-2 text-[11px]"
                  >
                    <span className="font-semibold uppercase text-white">{s.system}</span>
                    <span className="text-[#A7F3D0]">{s.reference_id}</span>
                    <Badge tone={s.status === 'SUCCESS' ? 'green' : 'red'}>{s.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>

      {activeErpModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm">
          <div className="w-full max-w-2xl rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-6 shadow-glow">
            <div className="flex items-center justify-between border-b border-[#22C55E]/35 pb-3">
              <div className="flex items-center gap-2">
                <FileCode size={20} className="text-[#4ADE80]" />
                <h3 className="font-bold text-white">{activeErpModal.toUpperCase()} Export Payload</h3>
              </div>
              <button
                onClick={() => setActiveErpModal(null)}
                className="text-sm font-semibold text-[#A7F3D0] transition hover:text-white"
              >
                ✕ Close
              </button>
            </div>
            <div className="mt-4">
              <pre className="max-h-80 overflow-auto rounded-xl border border-[#22C55E]/50 bg-black p-4 font-mono text-xs text-[#4ADE80]">
                {erpPayload ? JSON.stringify(erpPayload, null, 2) : 'Loading payload...'}
              </pre>
            </div>
            <div className="mt-5 flex items-center justify-between border-t border-[#22C55E]/35 pt-3">
              <button
                onClick={handleCopyPayload}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#22C55E] bg-transparent px-4 py-2 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
              >
                {copiedPayload ? <Check size={14} className="text-[#4ADE80]" /> : <Copy size={14} />}
                {copiedPayload ? 'Copied!' : 'Copy JSON'}
              </button>
              <button
                onClick={() => handleDownloadPayload(activeErpModal)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#22C55E] px-4 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80]"
              >
                <Download size={14} /> Download JSON
              </button>
            </div>
          </div>
        </div>
      )}
    </Shell>
  );
}

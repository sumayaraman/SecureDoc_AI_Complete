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
  TrendingUp,
  Building,
  Copy,
  Check,
  FileCode,
  ShieldCheck,
  UserCheck,
  Plus,
  Trash2,
  History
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
        <div className="py-20 text-center text-sm text-slate-500">Loading invoice intelligence...</div>
      </Shell>
    );
  }

  if (!invoice) {
    return (
      <Shell>
        <div className="py-20 text-center text-slate-700">Invoice not found.</div>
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
      <div className="flex items-center justify-between flex-wrap gap-2">
        <button
          onClick={() => router.back()}
          className="flex items-center gap-2 text-sm font-semibold text-slate-500 hover:text-slate-800 transition"
        >
          <ArrowLeft size={16} /> Back to invoices
        </button>
        <div className="flex items-center gap-2 flex-wrap">
          {invoice.extraction_method && (
            <Badge tone="blue">Extractor: {invoice.extraction_method}</Badge>
          )}
          <Badge
            tone={
              invoice.status === 'PROCESSED'
                ? 'green'
                : invoice.status === 'DUPLICATE'
                ? 'red'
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
          <p className="text-sm font-medium text-indigo-600">Invoice Review & Corrections</p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">
            {invoice.invoice_number || 'Missing Invoice #'}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{invoice.filename || 'Document'}</p>
        </div>
      </div>

      {feedback && (
        <div
          className={`mt-4 rounded-xl p-3 text-sm font-medium border ${
            feedback.success
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        {/* Left Column */}
        <div className="space-y-6">
          <Card className="overflow-hidden border border-slate-200">
            <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/50 p-4">
              <span className="font-bold text-sm text-slate-800">Original Document</span>
              <button
                onClick={() =>
                  downloadBlob(`/documents/${invoice.document_id}/download`, invoice.filename || 'invoice')
                }
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:text-indigo-800 transition"
              >
                <Download size={14} /> Download File
              </button>
            </div>
            <div className="grid min-h-[220px] place-items-center bg-slate-50/30 p-6 text-center text-sm text-slate-500">
              <div>
                <p className="font-semibold text-slate-700">{invoice.filename}</p>
                <p className="text-xs text-slate-400 mt-1">Confidence: {Number(invoice.confidence || 0).toFixed(0)}%</p>
                <button
                  onClick={() =>
                    downloadBlob(`/documents/${invoice.document_id}/download`, invoice.filename || 'invoice')
                  }
                  className="mt-4 inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  <Download size={14} /> Download Original
                </button>
              </div>
            </div>
          </Card>

          {/* Validation & Uncertain Fields */}
          <Card className="p-5 border border-slate-200">
            <h2 className="font-bold text-slate-900 text-base">Validation & Review Flags</h2>
            <div className="mt-4 flex items-start gap-3">
              {invoice.validation?.valid ? (
                <CheckCircle2 size={22} className="text-emerald-600 shrink-0" />
              ) : (
                <AlertTriangle size={22} className="text-amber-600 shrink-0" />
              )}
              <div className="space-y-2 flex-1">
                <p className="font-bold text-sm text-slate-900">
                  {invoice.validation?.valid ? 'All Validation Checks Passed' : 'Manual Review Required'}
                </p>
                {validationErrors.length > 0 ? (
                  <ul className="list-disc list-inside space-y-1 text-xs text-amber-800 bg-amber-50/80 border border-amber-200 rounded-xl p-3">
                    {validationErrors.map((err, idx) => (
                      <li key={idx}>{err}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-slate-500">{invoice.validation?.message || 'Validated successfully.'}</p>
                )}
                {uncertainFields.length > 0 && (
                  <div className="text-xs text-slate-600 pt-1">
                    <span className="font-semibold">Uncertain / Missing Fields:</span>{' '}
                    {uncertainFields.map((f, i) => (
                      <span key={i} className="inline-block mr-1.5 mt-1 rounded bg-slate-100 px-2 py-0.5 text-[11px] font-mono text-slate-700">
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
                  className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                >
                  Approve Invoice
                </button>
              )}
              {invoice.status === 'PROCESSED' && (
                <button
                  onClick={() => handleReview(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50 transition"
                >
                  Re-open for Review
                </button>
              )}
            </div>
          </Card>

          {/* Correction History */}
          {corrections.length > 0 && (
            <Card className="p-5 border border-slate-200">
              <div className="flex items-center gap-2">
                <History size={18} className="text-indigo-600" />
                <h2 className="font-bold text-slate-900 text-base">Correction History</h2>
              </div>
              <div className="mt-3 space-y-2 max-h-48 overflow-y-auto">
                {corrections.map((c: any) => (
                  <div key={c.id} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="text-[11px] text-slate-400 mb-1">
                      {new Date(c.created_at).toLocaleString()}
                    </div>
                    <pre className="text-[11px] font-mono text-slate-700 whitespace-pre-wrap">
                      {JSON.stringify(c.changes)}
                    </pre>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Vendor Intelligence */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldAlert size={20} className="text-indigo-600" />
                <h2 className="font-bold text-slate-900 text-base">Vendor Intelligence</h2>
              </div>
              <span className="text-xs text-slate-400">{anomalies.length} alerts</span>
            </div>
            {anomalies.length === 0 ? (
              <div className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 text-xs text-emerald-800 flex items-center gap-2">
                <ShieldCheck size={18} className="text-emerald-600 shrink-0" />
                <span>No vendor anomalies detected.</span>
              </div>
            ) : (
              <div className="mt-3 space-y-2">
                {anomalies.map((a: any, idx: number) => (
                  <div key={idx} className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900">
                    <p className="font-bold">{a.title}</p>
                    <p className="mt-0.5">{a.description}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5 border border-slate-200">
            <div className="flex items-center gap-2">
              <UserCheck size={18} className="text-indigo-600" />
              <h2 className="font-bold text-slate-900 text-base">Approval Tier</h2>
            </div>
            <p className="mt-2 text-xs text-slate-600">
              <b>{workflow.approval_tier || 'STANDARD'}</b> — {workflow.threshold_note || 'Standard review policy.'}
            </p>
          </Card>
        </div>

        {/* Right Column: Editable Fields, Editable Line Items, ERP */}
        <div className="space-y-6">
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-slate-900 text-base">Extracted Invoice Fields</h2>
              <button
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 transition"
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
                  <span className="mb-1 block font-medium text-slate-500">{label}</span>
                  <input
                    type="text"
                    placeholder="Missing (null)"
                    value={invoice[key] ?? ''}
                    onChange={e => updateField(key, e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </label>
              ))}
            </div>
          </Card>

          {/* Editable Line Items */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-slate-900 text-base">Line Items ({editableItems.length})</h2>
              <button
                type="button"
                onClick={addLineItem}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Plus size={14} /> Add Line Item
              </button>
            </div>

            {editableItems.length > 0 ? (
              <div className="mt-4 space-y-2">
                <div className="grid grid-cols-[1fr_70px_90px_90px_32px] gap-2 px-1 text-[11px] font-bold text-slate-500 uppercase">
                  <span>Description</span>
                  <span className="text-right">Qty</span>
                  <span className="text-right">Price</span>
                  <span className="text-right">Total</span>
                  <span />
                </div>
                {editableItems.map((item, idx) => (
                  <div key={idx} className="grid grid-cols-[1fr_70px_90px_90px_32px] gap-2 items-center">
                    <input
                      value={item.description ?? ''}
                      onChange={e => updateLineItem(idx, 'description', e.target.value)}
                      className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.quantity ?? 1}
                      onChange={e => updateLineItem(idx, 'quantity', e.target.value)}
                      className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs text-right"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.unit_price ?? 0}
                      onChange={e => updateLineItem(idx, 'unit_price', e.target.value)}
                      className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs text-right"
                    />
                    <input
                      type="number"
                      step="any"
                      value={item.total ?? 0}
                      onChange={e => updateLineItem(idx, 'total', e.target.value)}
                      className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs text-right font-semibold"
                    />
                    <button
                      type="button"
                      onClick={() => removeLineItem(idx)}
                      aria-label="Delete line item"
                      className="p-1.5 text-slate-400 hover:text-rose-600"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-400">No line items extracted. Add items manually if needed.</p>
            )}
          </Card>

          {/* ERP Sync Card */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="font-bold text-slate-900 text-base">ERP & Accounting Sync</h2>
                <p className="text-xs text-slate-500 mt-0.5">Export or push approved invoices</p>
              </div>
              <Badge tone="purple">ENTERPRISE ERP</Badge>
            </div>
            {syncMessage && (
              <div
                className={`mt-4 rounded-xl p-3 text-xs font-medium border ${
                  syncMessage.success
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                    : 'bg-rose-50 border-rose-200 text-rose-800'
                }`}
              >
                {syncMessage.text}
              </div>
            )}
            <div className="mt-4 grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {[
                { name: 'QuickBooks', key: 'quickbooks' },
                { name: 'Xero', key: 'xero' },
                { name: 'SAP', key: 'sap' },
                { name: 'NetSuite', key: 'netsuite' },
              ].map(erp => (
                <div key={erp.key} className="rounded-xl border border-slate-200 p-3 bg-white flex flex-col justify-between">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-xs text-slate-800">{erp.name}</span>
                    <button
                      onClick={() => handleViewErpPayload(erp.key)}
                      className="text-[11px] text-slate-400 hover:text-indigo-600 transition"
                      title="Inspect JSON Payload"
                    >
                      <FileCode size={14} />
                    </button>
                  </div>
                  <button
                    onClick={() => handleSyncErp(erp.key)}
                    disabled={syncing !== null || !isProcessed}
                    className="mt-3 w-full rounded-lg bg-slate-900 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-50 transition"
                  >
                    {syncing === erp.key ? 'Syncing...' : '1-Click Sync'}
                  </button>
                </div>
              ))}
            </div>
            {erpSyncs.length > 0 && (
              <div className="mt-4 border-t border-slate-100 pt-3 space-y-1.5">
                {erpSyncs.map((s: any) => (
                  <div key={s.id} className="flex items-center justify-between text-[11px] bg-slate-50 p-2 rounded-lg">
                    <span className="font-semibold text-slate-700 uppercase">{s.system}</span>
                    <span className="text-slate-500">{s.reference_id}</span>
                    <Badge tone={s.status === 'SUCCESS' ? 'green' : 'red'}>{s.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>

      {activeErpModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl rounded-2xl bg-white p-6 shadow-xl border border-slate-200">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <FileCode size={20} className="text-indigo-600" />
                <h3 className="font-bold text-slate-900">{activeErpModal.toUpperCase()} Export Payload</h3>
              </div>
              <button onClick={() => setActiveErpModal(null)} className="text-sm font-semibold text-slate-400 hover:text-slate-600">
                ✕ Close
              </button>
            </div>
            <div className="mt-4">
              <pre className="max-h-80 overflow-auto rounded-xl bg-slate-950 p-4 text-xs font-mono text-emerald-400">
                {erpPayload ? JSON.stringify(erpPayload, null, 2) : 'Loading payload...'}
              </pre>
            </div>
            <div className="mt-5 flex items-center justify-between pt-3 border-t border-slate-100">
              <button
                onClick={handleCopyPayload}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                {copiedPayload ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                {copiedPayload ? 'Copied!' : 'Copy JSON'}
              </button>
              <button
                onClick={() => handleDownloadPayload(activeErpModal)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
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

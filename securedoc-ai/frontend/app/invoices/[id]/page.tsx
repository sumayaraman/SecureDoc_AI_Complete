'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { Shell } from '../../../components/shell';
import { Card, Badge, Button } from '../../../components/ui';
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
  RefreshCw,
  ExternalLink,
  Copy,
  Check,
  FileCode,
  ShieldCheck,
  UserCheck
} from 'lucide-react';

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [invoice, setInvoice] = useState<any>(null);
  const [busy, setBusy] = useState(true);
  const [saving, setSaving] = useState(false);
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
    } catch (err) {
      console.error(err);
    } finally {
      setBusy(false);
    }
  }

  const updateField = (key: string, val: any) => {
    setInvoice((prev: any) => ({ ...prev, [key]: val }));
  };

  async function handleSave() {
    setSaving(true);
    try {
      await api(`/invoices/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          vendor_name: invoice.vendor,
          invoice_number: invoice.invoice_number,
          invoice_date: invoice.date,
          due_date: invoice.due_date,
          subtotal: Number(invoice.subtotal),
          discount: Number(invoice.discount),
          tax: Number(invoice.tax),
          total: Number(invoice.amount),
          currency: invoice.currency,
        }),
      });
      await loadInvoice();
    } finally {
      setSaving(false);
    }
  }

  async function handleReview(approved: boolean) {
    try {
      await api(`/invoices/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({ approved }),
      });
      await loadInvoice();
    } catch (err: any) {
      alert(err.message || 'Approval action failed');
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
    } catch (err) {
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
      URL.revokeObjectURL(url);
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

  return (
    <Shell>
      {/* Header & Navigation */}
      <div className="flex items-center justify-between">
        <button
          onClick={() => router.back()}
          className="flex items-center gap-2 text-sm font-semibold text-slate-500 hover:text-slate-800 transition"
        >
          <ArrowLeft size={16} /> Back to invoices
        </button>
        <div className="flex items-center gap-3">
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
          {workflow.approval_tier === 'AUTO_APPROVED' && (
            <Badge tone="green">AUTO-APPROVED</Badge>
          )}
          {workflow.approval_tier === 'MANAGER_REQUIRED' && (
            <Badge tone="purple">MANAGER SIGN-OFF REQUIRED</Badge>
          )}
        </div>
      </div>

      <div className="mt-4 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm font-medium text-indigo-600">Invoice Intelligence & Review</p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">
            {invoice.invoice_number || 'Unnamed Invoice'}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{invoice.filename || 'Document'}</p>
        </div>
      </div>

      {/* Main Grid Layout */}
      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1.15fr]">
        {/* Left Column: Original Document & Anomaly Intelligence */}
        <div className="space-y-6">
          {/* Document Preview Card */}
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
            <div className="grid min-h-[300px] place-items-center bg-slate-50/30 p-6 text-center text-sm text-slate-500">
              <div>
                <p className="font-semibold text-slate-700">{invoice.filename}</p>
                <p className="text-xs text-slate-400 mt-1">Multi-page OCR and text extraction complete</p>
                <button
                  onClick={() =>
                    downloadBlob(`/documents/${invoice.document_id}/download`, invoice.filename || 'invoice')
                  }
                  className="mt-4 inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  <Download size={14} /> View Document
                </button>
              </div>
            </div>
          </Card>

          {/* VENDOR INTELLIGENCE & ANOMALY DETECTION */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldAlert size={20} className="text-indigo-600" />
                <h2 className="font-bold text-slate-900 text-base">Vendor Intelligence & Fraud Shield</h2>
              </div>
              <span className="text-xs text-slate-400">
                {anomalies.length} {anomalies.length === 1 ? 'alert' : 'alerts'}
              </span>
            </div>

            {anomalies.length === 0 ? (
              <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 text-xs text-emerald-800 flex items-center gap-3">
                <ShieldCheck size={20} className="text-emerald-600 shrink-0" />
                <div>
                  <p className="font-bold">All vendor checks verified</p>
                  <p className="mt-0.5 text-emerald-700">
                    No price increases, remit changes, or fraud indicators detected against historical records.
                  </p>
                </div>
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {anomalies.map((a: any, idx: number) => {
                  const isCritical = a.severity === 'CRITICAL';
                  const isWarning = a.severity === 'WARNING';
                  return (
                    <div
                      key={idx}
                      className={`rounded-xl border p-4 text-xs ${
                        isCritical
                          ? 'border-rose-200 bg-rose-50/80 text-rose-900'
                          : isWarning
                          ? 'border-amber-200 bg-amber-50/80 text-amber-900'
                          : 'border-blue-200 bg-blue-50/80 text-blue-900'
                      }`}
                    >
                      <div className="flex items-start gap-2.5">
                        {isCritical ? (
                          <AlertTriangle size={18} className="text-rose-600 shrink-0 mt-0.5" />
                        ) : isWarning ? (
                          <TrendingUp size={18} className="text-amber-600 shrink-0 mt-0.5" />
                        ) : (
                          <Building size={18} className="text-blue-600 shrink-0 mt-0.5" />
                        )}
                        <div>
                          <p className="font-bold text-sm">{a.title}</p>
                          <p className="mt-1 leading-relaxed">{a.description}</p>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>

          {/* APPROVAL HIERARCHY & WORKFLOW RULES */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center gap-2">
              <UserCheck size={20} className="text-indigo-600" />
              <h2 className="font-bold text-slate-900 text-base">Approval Routing Policy</h2>
            </div>

            <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-xs text-slate-700 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-bold text-slate-900">Policy Tier:</span>
                <span className="font-semibold text-indigo-700 uppercase">{workflow.approval_tier || 'STANDARD'}</span>
              </div>
              <p className="text-slate-600 leading-relaxed">
                {workflow.threshold_note || 'Standard invoice review routing applies.'}
              </p>
              {workflow.approved_by && (
                <div className="pt-2 border-t border-slate-200/60 text-[11px] text-slate-500">
                  Approved by <span className="font-bold text-slate-800">{workflow.approved_by}</span> on{' '}
                  {workflow.approved_at ? new Date(workflow.approved_at).toLocaleString() : ''}
                </div>
              )}
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              {invoice.status === 'NEEDS_REVIEW' && (
                <button
                  onClick={() => handleReview(true)}
                  className="rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                >
                  Approve Invoice
                </button>
              )}
              {invoice.status === 'PROCESSED' && (
                <button
                  onClick={() => handleReview(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-50 transition"
                >
                  Re-open for Review
                </button>
              )}
            </div>
          </Card>
        </div>

        {/* Right Column: Extracted Fields, Validation, Line Items & ERP Sync */}
        <div className="space-y-6">
          {/* ERP & ACCOUNTING SYSTEM INTEGRATIONS */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="font-bold text-slate-900 text-base">ERP & Accounting Sync</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  1-Click push or export to enterprise accounting systems
                </p>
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
                { name: 'QuickBooks', key: 'quickbooks', color: 'bg-emerald-600' },
                { name: 'Xero', key: 'xero', color: 'bg-sky-600' },
                { name: 'SAP', key: 'sap', color: 'bg-amber-600' },
                { name: 'NetSuite', key: 'netsuite', color: 'bg-indigo-600' },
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

            {/* ERP Sync History */}
            {erpSyncs.length > 0 && (
              <div className="mt-4 border-t border-slate-100 pt-3">
                <p className="text-xs font-bold text-slate-700 mb-2">Sync History:</p>
                <div className="space-y-1.5 max-h-24 overflow-y-auto">
                  {erpSyncs.map((s: any) => (
                    <div key={s.id} className="flex items-center justify-between text-[11px] bg-slate-50 p-2 rounded-lg">
                      <span className="font-semibold text-slate-700 uppercase">{s.system}</span>
                      <span className="text-slate-500">{s.reference_id}</span>
                      <Badge tone={s.status === 'SUCCESS' ? 'green' : 'red'}>{s.status}</Badge>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Card>

          {/* Mathematical Validation Card */}
          <Card className="p-5 border border-slate-200">
            <h2 className="font-bold text-slate-900 text-base">Mathematical Validation</h2>
            <div className="mt-4 flex items-start gap-3">
              {invoice.validation?.valid ? (
                <CheckCircle2 size={22} className="text-emerald-600 shrink-0" />
              ) : (
                <AlertTriangle size={22} className="text-amber-600 shrink-0" />
              )}
              <div>
                <p className="font-bold text-sm text-slate-900">
                  {invoice.validation?.valid ? 'Calculations Validated (100% Match)' : 'Calculation Discrepancy Flagged'}
                </p>
                <p className="mt-1 text-xs text-slate-500 leading-relaxed">
                  {invoice.validation?.message || 'Validation results loaded.'}
                </p>
                {invoice.validation?.difference !== undefined && Number(invoice.validation.difference) !== 0 && (
                  <p className="mt-1 text-xs font-semibold text-amber-700">
                    Difference: {invoice.currency} {Number(invoice.validation.difference).toFixed(2)}
                  </p>
                )}
              </div>
            </div>
          </Card>

          {/* Extracted Fields Card */}
          <Card className="p-5 border border-slate-200">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-slate-900 text-base">Extracted Invoice Fields</h2>
              <button
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50 transition"
              >
                <Save size={14} /> {saving ? 'Saving...' : 'Save Changes'}
              </button>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {[
                ['invoice_number', 'Invoice Number'],
                ['vendor', 'Vendor Name'],
                ['date', 'Invoice Date'],
                ['due_date', 'Due Date'],
                ['subtotal', 'Subtotal'],
                ['discount', 'Discount'],
                ['tax', 'Tax / VAT'],
                ['amount', 'Grand Total'],
                ['currency', 'Currency'],
              ].map(([key, label]) => (
                <label key={key} className="text-xs">
                  <span className="mb-1 block font-medium text-slate-500">{label}</span>
                  <input
                    type="text"
                    value={invoice[key] ?? ''}
                    onChange={e => updateField(key, e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </label>
              ))}
            </div>
          </Card>

          {/* Line Items Card */}
          <Card className="p-5 border border-slate-200">
            <h2 className="font-bold text-slate-900 text-base">Itemized Line Items</h2>
            {invoice.items?.length ? (
              <div className="mt-4 divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200">
                <div className="grid grid-cols-[1fr_80px_100px_100px] bg-slate-50 p-2.5 text-[11px] font-bold text-slate-600 uppercase tracking-wider">
                  <span>Description</span>
                  <span className="text-right">Qty</span>
                  <span className="text-right">Unit Price</span>
                  <span className="text-right">Total</span>
                </div>
                {invoice.items.map((item: any) => (
                  <div
                    key={item.id}
                    className="grid grid-cols-[1fr_80px_100px_100px] items-center p-2.5 text-xs text-slate-800 hover:bg-slate-50/50"
                  >
                    <span className="font-medium truncate pr-2">{item.description}</span>
                    <span className="text-right text-slate-500">{item.quantity}</span>
                    <span className="text-right text-slate-500">
                      {Number(item.unit_price).toFixed(2)}
                    </span>
                    <span className="text-right font-bold text-slate-900">
                      {Number(item.total).toFixed(2)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-400">No line items extracted.</p>
            )}
          </Card>
        </div>
      </div>

      {/* ERP Payload Modal */}
      {activeErpModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl rounded-2xl bg-white p-6 shadow-xl border border-slate-200">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <FileCode size={20} className="text-indigo-600" />
                <h3 className="font-bold text-slate-900">
                  {activeErpModal.toUpperCase()} Export Payload
                </h3>
              </div>
              <button
                onClick={() => setActiveErpModal(null)}
                className="text-sm font-semibold text-slate-400 hover:text-slate-600"
              >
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

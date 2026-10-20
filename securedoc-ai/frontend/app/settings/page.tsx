'use client';

import { useEffect, useState } from 'react';
import { Shell } from '../../components/shell';
import { Card, Badge, Button } from '../../components/ui';
import { api } from '../../lib/api';
import {
  Building2,
  Bell,
  Shield,
  Webhook,
  Plus,
  Trash2,
  Send,
  CheckCircle2,
  AlertCircle,
  Copy,
  Check,
  Mail,
  ShieldCheck,
  UserCheck,
  SlidersHorizontal,
  ExternalLink
} from 'lucide-react';

export default function Settings() {
  const [orgData, setOrgData] = useState<any>(null);
  const [webhooks, setWebhooks] = useState<any[]>([]);
  const [busy, setBusy] = useState(true);
  const [showAddWebhook, setShowAddWebhook] = useState(false);
  const [newWebhook, setNewWebhook] = useState({
    name: '',
    url: '',
    erp_system: 'quickbooks',
    auto_sync: false,
    secret: ''
  });
  const [creatingWebhook, setCreatingWebhook] = useState(false);
  const [testingWebhookId, setTestingWebhookId] = useState<number | null>(null);
  const [testResult, setTestResult] = useState<Record<number, { success: boolean; msg: string }>>({});
  const [copiedEmail, setCopiedEmail] = useState(false);

  useEffect(() => {
    loadSettings();
  }, []);

  async function loadSettings() {
    try {
      const [orgRes, whRes] = await Promise.all([
        api('/settings/organization').catch(() => null),
        api('/settings/webhooks').catch(() => ({ items: [] }))
      ]);
      setOrgData(orgRes);
      setWebhooks(whRes?.items || []);
    } catch (err) {
      console.error(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleAddWebhook(e: React.FormEvent) {
    e.preventDefault();
    if (!newWebhook.name || !newWebhook.url) return;
    setCreatingWebhook(true);
    try {
      await api('/settings/webhooks', {
        method: 'POST',
        body: JSON.stringify(newWebhook)
      });
      setNewWebhook({
        name: '',
        url: '',
        erp_system: 'quickbooks',
        auto_sync: false,
        secret: ''
      });
      setShowAddWebhook(false);
      await loadSettings();
    } catch (err: any) {
      alert(err.message || 'Failed to create webhook');
    } finally {
      setCreatingWebhook(false);
    }
  }

  async function handleTestWebhook(id: number) {
    setTestingWebhookId(id);
    try {
      const res = await api(`/settings/webhooks/${id}/test`, { method: 'POST' });
      setTestResult(prev => ({
        ...prev,
        [id]: {
          success: res.success,
          msg: res.success ? `Status ${res.status_code}: Ping succeeded!` : `Error: ${res.response || 'Unreachable'}`
        }
      }));
    } catch (err: any) {
      setTestResult(prev => ({
        ...prev,
        [id]: { success: false, msg: err.message || 'Connection test failed' }
      }));
    } finally {
      setTestingWebhookId(null);
    }
  }

  async function handleDeleteWebhook(id: number) {
    if (!confirm('Are you sure you want to remove this webhook?')) return;
    try {
      await api(`/settings/webhooks/${id}`, { method: 'DELETE' });
      await loadSettings();
    } catch (err: any) {
      alert(err.message || 'Failed to delete webhook');
    }
  }

  if (busy) {
    return (
      <Shell>
        <div className="py-20 text-center text-sm text-slate-500">Loading settings...</div>
      </Shell>
    );
  }

  const inboundEmail = orgData?.inbound_email || 'invoices@securedoc.ai';

  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-indigo-600">Enterprise Configuration</p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">Settings & Integrations</h1>
        <p className="mt-1 text-sm text-slate-500">
          Manage your organization rules, ERP webhooks, approval policies, and email intake.
        </p>
      </div>

      <div className="mt-8 space-y-8">
        {/* SECTION 1: INBOUND EMAIL INTAKE */}
        <Card className="p-6 border border-slate-200">
          <div className="flex items-center justify-between pb-4 border-b border-slate-100">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl bg-purple-50 text-purple-600">
                <Mail size={20} />
              </div>
              <div>
                <h2 className="font-bold text-slate-900 text-base">Inbound Email Intake</h2>
                <p className="text-xs text-slate-500">Automatic invoice ingestion via dedicated email inbox</p>
              </div>
            </div>
            <Badge tone="purple">ACTIVE INBOX</Badge>
          </div>

          <div className="mt-5 grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <span className="text-xs font-semibold text-slate-500 block mb-1">Dedicated Intake Email:</span>
              <div className="flex items-center gap-2">
                <code className="flex-1 bg-white border border-slate-200 px-3 py-2 rounded-lg text-xs font-mono font-bold text-indigo-700 select-all truncate">
                  {inboundEmail}
                </code>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(inboundEmail);
                    setCopiedEmail(true);
                    setTimeout(() => setCopiedEmail(false), 2000);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-sm shrink-0"
                >
                  {copiedEmail ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                  {copiedEmail ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-600 space-y-1.5">
              <span className="font-bold text-slate-800 block">How to use:</span>
              <p>• Forward PDF/Excel billing emails directly from your inbox.</p>
              <p>• Provide this address to recurring vendors on purchase orders.</p>
              <p>• Attachments are automatically extracted, verified, and placed in your review queue.</p>
            </div>
          </div>
        </Card>

        {/* SECTION 2: APPROVAL HIERARCHY & WORKFLOW RULES */}
        <Card className="p-6 border border-slate-200">
          <div className="flex items-center justify-between pb-4 border-b border-slate-100">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl bg-indigo-50 text-indigo-600">
                <UserCheck size={20} />
              </div>
              <div>
                <h2 className="font-bold text-slate-900 text-base">Approval Routing Policies</h2>
                <p className="text-xs text-slate-500">Deterministic spend thresholds and approval workflows</p>
              </div>
            </div>
            <Badge tone="green">POLICY ENFORCED</Badge>
          </div>

          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-emerald-900">
                <span>Tier 1: Auto-Approval</span>
                <span className="text-[10px] bg-emerald-100 text-emerald-800 px-2 py-0.5 rounded">≤ $500</span>
              </div>
              <p className="mt-2 text-emerald-800 leading-relaxed">
                Invoices under $500 with 100% mathematical validity and zero fraud flags automatically advance to Approved status.
              </p>
            </div>

            <div className="rounded-xl border border-blue-200 bg-blue-50/40 p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-blue-900">
                <span>Tier 2: Standard Review</span>
                <span className="text-[10px] bg-blue-100 text-blue-800 px-2 py-0.5 rounded">$500 – $5,000</span>
              </div>
              <p className="mt-2 text-blue-800 leading-relaxed">
                Requires standard review from an authorized organization member before accounting sync or payment release.
              </p>
            </div>

            <div className="rounded-xl border border-purple-200 bg-purple-50/40 p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-purple-900">
                <span>Tier 3: Executive Approval</span>
                <span className="text-[10px] bg-purple-100 text-purple-800 px-2 py-0.5 rounded">&gt; $5,000</span>
              </div>
              <p className="mt-2 text-purple-800 leading-relaxed">
                High-value invoices strictly require manager or organization owner sign-off. Members cannot approve alone.
              </p>
            </div>
          </div>
        </Card>

        {/* SECTION 3: ERP & ACCOUNTING SYSTEM WEBHOOKS */}
        <Card className="p-6 border border-slate-200">
          <div className="flex items-center justify-between pb-4 border-b border-slate-100">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl bg-amber-50 text-amber-600">
                <Webhook size={20} />
              </div>
              <div>
                <h2 className="font-bold text-slate-900 text-base">ERP & Webhook Integrations</h2>
                <p className="text-xs text-slate-500">
                  Connect QuickBooks, Xero, SAP, NetSuite, or custom endpoints
                </p>
              </div>
            </div>
            <button
              onClick={() => setShowAddWebhook(!showAddWebhook)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 transition"
            >
              <Plus size={14} /> Add Webhook
            </button>
          </div>

          {/* New Webhook Form */}
          {showAddWebhook && (
            <form onSubmit={handleAddWebhook} className="mt-5 rounded-2xl border border-indigo-100 bg-indigo-50/30 p-5 space-y-4">
              <h3 className="font-bold text-sm text-slate-900">Configure Webhook / ERP Endpoint</h3>
              <div className="grid gap-3 sm:grid-cols-3">
                <label className="text-xs">
                  <span className="mb-1 block font-medium text-slate-600">Webhook Name</span>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Production QuickBooks Sync"
                    value={newWebhook.name}
                    onChange={e => setNewWebhook({ ...newWebhook, name: e.target.value })}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                  />
                </label>
                <label className="text-xs">
                  <span className="mb-1 block font-medium text-slate-600">Target ERP System</span>
                  <select
                    value={newWebhook.erp_system}
                    onChange={e => setNewWebhook({ ...newWebhook, erp_system: e.target.value })}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                  >
                    <option value="quickbooks">QuickBooks Online</option>
                    <option value="xero">Xero</option>
                    <option value="sap">SAP IDoc / S/4HANA</option>
                    <option value="netsuite">Oracle NetSuite</option>
                    <option value="custom">Custom Webhook</option>
                  </select>
                </label>
                <label className="text-xs sm:col-span-1">
                  <span className="mb-1 block font-medium text-slate-600">Webhook URL</span>
                  <input
                    type="url"
                    required
                    placeholder="https://api.yourcompany.com/webhook"
                    value={newWebhook.url}
                    onChange={e => setNewWebhook({ ...newWebhook, url: e.target.value })}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                  />
                </label>
              </div>

              <div className="flex items-center justify-between pt-2">
                <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={newWebhook.auto_sync}
                    onChange={e => setNewWebhook({ ...newWebhook, auto_sync: e.target.checked })}
                    className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  <span>Automatically push invoices to this ERP upon approval</span>
                </label>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setShowAddWebhook(false)}
                    className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={creatingWebhook}
                    className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    {creatingWebhook ? 'Saving...' : 'Save Webhook'}
                  </button>
                </div>
              </div>
            </form>
          )}

          {/* Webhooks List */}
          <div className="mt-5 space-y-3">
            {webhooks.length === 0 ? (
              <p className="text-xs text-slate-400 py-3 text-center">
                No webhooks configured yet. Add a webhook to automatically synchronize approved invoices with QuickBooks, Xero, SAP, or NetSuite.
              </p>
            ) : (
              webhooks.map((wh: any) => (
                <div key={wh.id} className="rounded-xl border border-slate-200 p-4 bg-white space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <span className="font-bold text-sm text-slate-900">{wh.name}</span>
                      <Badge tone="purple">{wh.erp_system.toUpperCase()}</Badge>
                      {wh.auto_sync && <Badge tone="green">AUTO-SYNC</Badge>}
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => handleTestWebhook(wh.id)}
                        disabled={testingWebhookId === wh.id}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <Send size={12} /> {testingWebhookId === wh.id ? 'Testing...' : 'Test Ping'}
                      </button>
                      <button
                        onClick={() => handleDeleteWebhook(wh.id)}
                        className="text-slate-400 hover:text-rose-600 p-1.5 transition"
                        title="Delete Webhook"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                  <p className="text-xs font-mono text-slate-500 truncate">{wh.url}</p>

                  {testResult[wh.id] && (
                    <div
                      className={`text-[11px] p-2 rounded-lg font-medium ${
                        testResult[wh.id].success
                          ? 'bg-emerald-50 text-emerald-800'
                          : 'bg-rose-50 text-rose-800'
                      }`}
                    >
                      {testResult[wh.id].msg}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </Card>

        {/* SECTION 4: ORGANIZATION PROFILE */}
        <Card className="p-6 border border-slate-200">
          <div className="flex items-center gap-3 pb-4 border-b border-slate-100">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-slate-100 text-slate-700">
              <Building2 size={20} />
            </div>
            <div>
              <h2 className="font-bold text-slate-900 text-base">Organization Profile</h2>
              <p className="text-xs text-slate-500">Your multi-tenant workspace credentials and isolation</p>
            </div>
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 text-xs">
            <div className="p-3 bg-slate-50 rounded-xl">
              <span className="text-slate-500 block mb-0.5">Organization Name:</span>
              <span className="font-bold text-slate-900 text-sm">{orgData?.organization?.name || 'Acme Trading Ltd.'}</span>
            </div>
            <div className="p-3 bg-slate-50 rounded-xl">
              <span className="text-slate-500 block mb-0.5">Workspace ID:</span>
              <span className="font-mono font-bold text-slate-900">ORG-{orgData?.organization?.id || '1'}</span>
            </div>
          </div>
        </Card>
      </div>
    </Shell>
  );
}
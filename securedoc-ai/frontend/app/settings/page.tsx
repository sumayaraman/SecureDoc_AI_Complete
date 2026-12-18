'use client';

import { useEffect, useState } from 'react';
import { Shell } from '../../components/shell';
import { Card, Badge } from '../../components/ui';
import { api } from '../../lib/api';
import {
  Building2,
  Webhook,
  Plus,
  Trash2,
  Send,
  Copy,
  Check,
  Mail,
  UserCheck,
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
    secret: '',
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
        api('/settings/webhooks').catch(() => ({ items: [] })),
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
        body: JSON.stringify(newWebhook),
      });
      setNewWebhook({
        name: '',
        url: '',
        erp_system: 'quickbooks',
        auto_sync: false,
        secret: '',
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
          msg: res.success ? `Status ${res.status_code}: Ping succeeded!` : `Error: ${res.response || 'Unreachable'}`,
        },
      }));
    } catch (err: any) {
      setTestResult(prev => ({
        ...prev,
        [id]: { success: false, msg: err.message || 'Connection test failed' },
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
        <div className="py-20 text-center text-sm text-[#A7F3D0]">Loading settings...</div>
      </Shell>
    );
  }

  const inboundEmail = orgData?.inbound_email || 'invoices@securedoc.ai';

  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-[#4ADE80]">Enterprise Configuration</p>
        <h1 className="mt-1 text-2xl font-bold text-white">Settings & Integrations</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">
          Manage your organization rules, ERP webhooks, approval policies, and email intake.
        </p>
      </div>

      <div className="mt-8 space-y-8">
        <Card className="p-6">
          <div className="flex items-center justify-between border-b border-[#22C55E]/35 pb-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
                <Mail size={20} />
              </div>
              <div>
                <h2 className="text-base font-bold text-white">Inbound Email Intake</h2>
                <p className="text-xs text-[#6EE7B7]/80">Automatic invoice ingestion via dedicated email inbox</p>
              </div>
            </div>
            <Badge tone="purple">ACTIVE INBOX</Badge>
          </div>

          <div className="mt-5 grid gap-4 lg:grid-cols-2">
            <div className="rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-4">
              <span className="mb-1 block text-xs font-semibold text-[#A7F3D0]">Dedicated Intake Email:</span>
              <div className="flex items-center gap-2">
                <code className="flex-1 select-all truncate rounded-lg border border-[#22C55E]/50 bg-black px-3 py-2 font-mono text-xs font-bold text-[#4ADE80]">
                  {inboundEmail}
                </code>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(inboundEmail);
                    setCopiedEmail(true);
                    setTimeout(() => setCopiedEmail(false), 2000);
                  }}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-[#22C55E] bg-transparent px-3 py-2 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#052E16]"
                >
                  {copiedEmail ? <Check size={14} className="text-[#4ADE80]" /> : <Copy size={14} />}
                  {copiedEmail ? 'Copied' : 'Copy'}
                </button>
              </div>
            </div>

            <div className="space-y-1.5 rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-4 text-xs text-[#D1FAE5]">
              <span className="block font-bold text-white">How to use:</span>
              <p>• Forward PDF/Excel billing emails directly from your inbox.</p>
              <p>• Provide this address to recurring vendors on purchase orders.</p>
              <p>• Attachments are automatically extracted, verified, and placed in your review queue.</p>
            </div>
          </div>
        </Card>

        <Card className="p-6">
          <div className="flex items-center justify-between border-b border-[#22C55E]/35 pb-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
                <UserCheck size={20} />
              </div>
              <div>
                <h2 className="text-base font-bold text-white">Approval Routing Policies</h2>
                <p className="text-xs text-[#6EE7B7]/80">Deterministic spend thresholds and approval workflows</p>
              </div>
            </div>
            <Badge tone="green">POLICY ENFORCED</Badge>
          </div>

          <div className="mt-5 grid gap-4 sm:grid-cols-3">
            <div className="rounded-xl border border-[#22C55E] bg-[#022C22] p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-white">
                <span>Tier 1: Auto-Approval</span>
                <span className="rounded bg-[#22C55E] px-2 py-0.5 text-[10px] font-bold text-black">≤ $500</span>
              </div>
              <p className="mt-2 leading-relaxed text-[#A7F3D0]">
                Invoices under $500 with 100% mathematical validity and zero fraud flags automatically advance to Approved status.
              </p>
            </div>

            <div className="rounded-xl border border-[#38BDF8]/70 bg-[#022C22] p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-white">
                <span>Tier 2: Standard Review</span>
                <span className="rounded bg-[#38BDF8] px-2 py-0.5 text-[10px] font-bold text-black">$500 – $5,000</span>
              </div>
              <p className="mt-2 leading-relaxed text-[#A7F3D0]">
                Requires standard review from an authorized organization member before accounting sync or payment release.
              </p>
            </div>

            <div className="rounded-xl border border-[#F59E0B]/80 bg-[#022C22] p-4 text-xs">
              <div className="flex items-center justify-between font-bold text-white">
                <span>Tier 3: Executive Approval</span>
                <span className="rounded bg-[#F59E0B] px-2 py-0.5 text-[10px] font-bold text-black">&gt; $5,000</span>
              </div>
              <p className="mt-2 leading-relaxed text-[#A7F3D0]">
                High-value invoices strictly require manager or organization owner sign-off. Members cannot approve alone.
              </p>
            </div>
          </div>
        </Card>

        <Card className="p-6">
          <div className="flex items-center justify-between border-b border-[#22C55E]/35 pb-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
                <Webhook size={20} />
              </div>
              <div>
                <h2 className="text-base font-bold text-white">ERP & Webhook Integrations</h2>
                <p className="text-xs text-[#6EE7B7]/80">
                  Connect QuickBooks, Xero, SAP, NetSuite, or custom endpoints
                </p>
              </div>
            </div>
            <button
              onClick={() => setShowAddWebhook(!showAddWebhook)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#22C55E] px-3.5 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80]"
            >
              <Plus size={14} /> Add Webhook
            </button>
          </div>

          {showAddWebhook && (
            <form
              onSubmit={handleAddWebhook}
              className="mt-5 space-y-4 rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-5"
            >
              <h3 className="text-sm font-bold text-white">Configure Webhook / ERP Endpoint</h3>
              <div className="grid gap-3 sm:grid-cols-3">
                <label className="text-xs">
                  <span className="mb-1 block font-medium text-[#A7F3D0]">Webhook Name</span>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Production QuickBooks Sync"
                    value={newWebhook.name}
                    onChange={e => setNewWebhook({ ...newWebhook, name: e.target.value })}
                    className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                  />
                </label>
                <label className="text-xs">
                  <span className="mb-1 block font-medium text-[#A7F3D0]">Target ERP System</span>
                  <select
                    value={newWebhook.erp_system}
                    onChange={e => setNewWebhook({ ...newWebhook, erp_system: e.target.value })}
                    className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                  >
                    <option value="quickbooks">QuickBooks Online</option>
                    <option value="xero">Xero</option>
                    <option value="sap">SAP IDoc / S/4HANA</option>
                    <option value="netsuite">Oracle NetSuite</option>
                    <option value="custom">Custom Webhook</option>
                  </select>
                </label>
                <label className="text-xs sm:col-span-1">
                  <span className="mb-1 block font-medium text-[#A7F3D0]">Webhook URL</span>
                  <input
                    type="url"
                    required
                    placeholder="https://api.yourcompany.com/webhook"
                    value={newWebhook.url}
                    onChange={e => setNewWebhook({ ...newWebhook, url: e.target.value })}
                    className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
                  />
                </label>
              </div>

              <div className="flex items-center justify-between pt-2">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-[#D1FAE5]">
                  <input
                    type="checkbox"
                    checked={newWebhook.auto_sync}
                    onChange={e => setNewWebhook({ ...newWebhook, auto_sync: e.target.checked })}
                    className="rounded border-[#22C55E] bg-[#022C22] text-[#22C55E] focus:ring-[#4ADE80]"
                  />
                  <span>Automatically push invoices to this ERP upon approval</span>
                </label>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setShowAddWebhook(false)}
                    className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#052E16]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={creatingWebhook}
                    className="rounded-xl bg-[#22C55E] px-4 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80] disabled:opacity-50"
                  >
                    {creatingWebhook ? 'Saving...' : 'Save Webhook'}
                  </button>
                </div>
              </div>
            </form>
          )}

          <div className="mt-5 space-y-3">
            {webhooks.length === 0 ? (
              <p className="py-3 text-center text-xs text-[#6EE7B7]/75">
                No webhooks configured yet. Add a webhook to automatically synchronize approved invoices with QuickBooks, Xero, SAP, or NetSuite.
              </p>
            ) : (
              webhooks.map((wh: any) => (
                <div key={wh.id} className="space-y-2 rounded-xl border border-[#22C55E]/60 bg-[#022C22] p-4">
                  <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
                    <div className="flex items-center gap-2.5">
                      <span className="text-sm font-bold text-white">{wh.name}</span>
                      <Badge tone="purple">{wh.erp_system.toUpperCase()}</Badge>
                      {wh.auto_sync && <Badge tone="green">AUTO-SYNC</Badge>}
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => handleTestWebhook(wh.id)}
                        disabled={testingWebhookId === wh.id}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-[#22C55E] bg-transparent px-3 py-1.5 text-xs font-semibold text-[#4ADE80] transition hover:bg-[#052E16]"
                      >
                        <Send size={12} /> {testingWebhookId === wh.id ? 'Testing...' : 'Test Ping'}
                      </button>
                      <button
                        onClick={() => handleDeleteWebhook(wh.id)}
                        className="p-1.5 text-[#6EE7B7]/75 transition hover:text-[#EF4444]"
                        title="Delete Webhook"
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                  <p className="truncate font-mono text-xs text-[#A7F3D0]">{wh.url}</p>

                  {testResult[wh.id] && (
                    <div
                      className={`rounded-lg p-2 text-[11px] font-medium ${
                        testResult[wh.id].success
                          ? 'border border-[#22C55E]/50 bg-[#052E16] text-[#4ADE80]'
                          : 'border border-[#EF4444] bg-[#EF4444]/20 text-[#FCA5A5]'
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

        <Card className="p-6">
          <div className="flex items-center gap-3 border-b border-[#22C55E]/35 pb-4">
            <div className="grid h-10 w-10 place-items-center rounded-xl border border-[#22C55E]/50 bg-[#022C22] text-[#4ADE80]">
              <Building2 size={20} />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">Organization Profile</h2>
              <p className="text-xs text-[#6EE7B7]/80">Your multi-tenant workspace credentials and isolation</p>
            </div>
          </div>
          <div className="mt-4 grid gap-4 text-xs sm:grid-cols-2">
            <div className="rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-3">
              <span className="mb-0.5 block text-[#6EE7B7]/80">Organization Name:</span>
              <span className="text-sm font-bold text-white">{orgData?.organization?.name || 'Acme Trading Ltd.'}</span>
            </div>
            <div className="rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-3">
              <span className="mb-0.5 block text-[#6EE7B7]/80">Workspace ID:</span>
              <span className="font-mono font-bold text-[#4ADE80]">ORG-{orgData?.organization?.id || '1'}</span>
            </div>
          </div>
        </Card>
      </div>
    </Shell>
  );
}

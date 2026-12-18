'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Shell } from '../../components/shell';
import { Card, Badge } from '../../components/ui';
import { api } from '../../lib/api';

export default function Invoices() {
  const [items, setItems] = useState<any[]>([]);
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const d = await api(`/invoices?q=${encodeURIComponent(q)}&status=${encodeURIComponent(status)}`);
      setItems(d.items || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, [status]);

  return (
    <Shell>
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm font-medium text-indigo-600">Invoice management</p>
          <h1 className="mt-1 text-2xl font-bold">Invoices</h1>
          <p className="mt-1 text-sm text-slate-500">Search, review and manage extracted invoices.</p>
        </div>
        <Link href="/upload" className="rounded-xl bg-indigo-600 px-4 py-2.5 text-center text-sm font-semibold text-white">
          Upload invoice
        </Link>
      </div>
      <Card className="mt-6 overflow-hidden">
        <div className="flex flex-col gap-3 border-b p-4 sm:flex-row">
          <input
            value={q}
            onChange={e => setQ(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && load()}
            placeholder="Search invoice or supplier"
            className="flex-1 rounded-xl border p-3 text-sm"
          />
          <select value={status} onChange={e => setStatus(e.target.value)} className="rounded-xl border p-3 text-sm">
            <option value="">All statuses</option>
            <option>PROCESSED</option>
            <option>NEEDS_REVIEW</option>
            <option>DUPLICATE</option>
          </select>
          <button onClick={load} className="rounded-xl bg-slate-900 px-4 text-sm font-semibold text-white">
            Search
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                {['Invoice', 'Supplier', 'Customer', 'Date', 'Amount', 'Confidence', 'Status', ''].map(h => (
                  <th key={h} className="px-5 py-3">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={8} className="p-10 text-center">
                    Loading...
                  </td>
                </tr>
              ) : (
                items.map(x => (
                  <tr className="border-t" key={x.id}>
                    <td className="px-5 py-4 font-semibold">{x.invoice_number || '—'}</td>
                    <td className="px-5 py-4 text-slate-500">{x.vendor || '—'}</td>
                    <td className="px-5 py-4 text-slate-500">{x.customer_name || '—'}</td>
                    <td className="px-5 py-4">{x.date || '—'}</td>
                    <td className="px-5 py-4 font-medium">
                      {x.amount !== null && x.amount !== undefined
                        ? `${Number(x.amount).toLocaleString()} ${x.currency || ''}`
                        : '—'}
                    </td>
                    <td className="px-5 py-4">{Number(x.confidence || 0).toFixed(0)}%</td>
                    <td className="px-5 py-4">
                      <Badge tone={x.status === 'PROCESSED' ? 'green' : x.status === 'DUPLICATE' ? 'red' : 'amber'}>
                        {x.status}
                      </Badge>
                    </td>
                    <td className="px-5 py-4">
                      <Link href={`/invoices/${x.id}`} className="font-semibold text-indigo-600">
                        View
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
          {!loading && !items.length && (
            <div className="p-12 text-center text-sm text-slate-500">No invoices yet. Upload your first invoice.</div>
          )}
        </div>
      </Card>
    </Shell>
  );
}

'use client';

import { FormEvent, Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Shell } from '../../components/shell';
import { Badge, Card } from '../../components/ui';
import { searchDocuments } from '../../lib/api';
import { Search as SearchIcon, Sparkles, Filter, ArrowRight } from 'lucide-react';

function SearchContent() {
  const searchParams = useSearchParams();
  const initialQ = searchParams.get('q') || '';
  const [q, setQ] = useState(initialQ);
  const [mode, setMode] = useState<'keyword' | 'semantic'>('keyword');
  const [status, setStatus] = useState('');
  const [supplier, setSupplier] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [results, setResults] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [searchedOnce, setSearchedOnce] = useState(false);

  async function runSearch(overrideQ?: string, overrideMode?: 'keyword' | 'semantic') {
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await searchDocuments({
        q: overrideQ !== undefined ? overrideQ : q,
        mode: overrideMode || mode,
        status,
        supplier,
        date_from: dateFrom,
        date_to: dateTo,
      });
      setResults(res.items || []);
      setSearchedOnce(true);
    } catch (err: any) {
      setErrorMsg(err.message || 'Search failed');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setQ(initialQ);
    runSearch(initialQ, mode);
  }, [initialQ]);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    runSearch();
  }

  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-[#4ADE80]">Document & Invoice Discovery</p>
        <h1 className="mt-1 text-2xl font-bold text-white">Search</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">
          Search across invoice headers, supplier/customer names, line-item descriptions, and extracted OCR text using exact keyword matching or semantic similarity.
        </p>
      </div>

      <Card className="mt-6 p-5">
        <form onSubmit={onSubmit} className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <SearchIcon className="absolute left-3.5 top-3 text-[#6EE7B7]/75" size={18} />
              <input
                value={q}
                onChange={e => setQ(e.target.value)}
                placeholder={
                  mode === 'semantic'
                    ? 'Ask by concept (e.g. "cloud GPU hardware" or "office chairs")...'
                    : 'Filter by invoice #, supplier, customer, item description, or raw text...'
                }
                className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] py-2.5 pl-10 pr-4 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              />
            </div>

            <div className="inline-flex shrink-0 rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-1">
              <button
                type="button"
                onClick={() => {
                  setMode('keyword');
                  runSearch(q, 'keyword');
                }}
                className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  mode === 'keyword'
                    ? 'bg-[#22C55E] text-black'
                    : 'text-[#A7F3D0] hover:text-white'
                }`}
              >
                Keyword
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode('semantic');
                  runSearch(q, 'semantic');
                }}
                className={`inline-flex items-center gap-1 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  mode === 'semantic'
                    ? 'bg-[#22C55E] text-black'
                    : 'text-[#A7F3D0] hover:text-white'
                }`}
              >
                <Sparkles size={13} /> Semantic
              </button>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="rounded-xl bg-[#22C55E] px-5 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80] disabled:opacity-50"
            >
              {loading ? 'Searching...' : 'Search'}
            </button>
          </div>

          <div className="grid gap-3 border-t border-[#22C55E]/35 pt-3 sm:grid-cols-4">
            <label className="text-xs">
              <span className="mb-1 flex items-center gap-1 font-medium text-[#A7F3D0]">
                <Filter size={11} /> Status
              </span>
              <select
                value={status}
                onChange={e => setStatus(e.target.value)}
                className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              >
                <option value="">All statuses</option>
                <option value="PROCESSED">PROCESSED</option>
                <option value="NEEDS_REVIEW">NEEDS_REVIEW</option>
                <option value="DUPLICATE">DUPLICATE</option>
                <option value="FAILED">FAILED</option>
                <option value="UNSUPPORTED">UNSUPPORTED</option>
              </select>
            </label>
            <label className="text-xs">
              <span className="mb-1 block font-medium text-[#A7F3D0]">Supplier</span>
              <input
                value={supplier}
                onChange={e => setSupplier(e.target.value)}
                placeholder="Filter supplier..."
                className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-xs text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              />
            </label>
            <label className="text-xs">
              <span className="mb-1 block font-medium text-[#A7F3D0]">Date From</span>
              <input
                type="date"
                value={dateFrom}
                onChange={e => setDateFrom(e.target.value)}
                className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              />
            </label>
            <label className="text-xs">
              <span className="mb-1 block font-medium text-[#A7F3D0]">Date To</span>
              <input
                type="date"
                value={dateTo}
                onChange={e => setDateTo(e.target.value)}
                className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] px-3 py-2 text-xs text-white focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              />
            </label>
          </div>
        </form>
      </Card>

      {errorMsg && (
        <div className="mt-4 rounded-xl border border-[#EF4444] bg-[#EF4444]/20 p-3 text-sm text-[#FCA5A5]">
          {errorMsg}
        </div>
      )}

      <div className="mt-6 space-y-3">
        {loading ? (
          <Card className="p-8 text-center text-sm text-[#A7F3D0]">Running {mode} search...</Card>
        ) : searchedOnce && results.length === 0 ? (
          <Card className="p-10 text-center text-sm text-[#A7F3D0]">No matching documents or invoices found.</Card>
        ) : (
          results.map((hit: any) => (
            <Card key={`${hit.document_id}-${hit.invoice_id || 'doc'}`} className="p-5">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-white">
                      {hit.invoice_number || hit.filename}
                    </span>
                    <Badge
                      tone={
                        hit.status === 'PROCESSED' || hit.status === 'COMPLETED'
                          ? 'green'
                          : hit.status === 'DUPLICATE' || hit.status === 'FAILED'
                          ? 'red'
                          : hit.status === 'PROCESSING'
                          ? 'blue'
                          : 'amber'
                      }
                    >
                      {hit.status}
                    </Badge>
                    {hit.score !== null && hit.score !== undefined && mode === 'semantic' && (
                      <Badge tone="purple">Similarity {(hit.score * 100).toFixed(1)}%</Badge>
                    )}
                  </div>
                  <p className="text-xs text-[#6EE7B7]/80">
                    Supplier: <span className="font-semibold text-[#D1FAE5]">{hit.supplier_name || '—'}</span> ·
                    Customer: <span className="font-semibold text-[#D1FAE5]">{hit.customer_name || '—'}</span> ·
                    Date: <span className="font-semibold text-[#D1FAE5]">{hit.invoice_date || '—'}</span> ·
                    Total:{' '}
                    <span className="font-semibold text-[#4ADE80]">
                      {hit.total !== null && hit.total !== undefined
                        ? `${hit.currency || ''} ${Number(hit.total).toLocaleString()}`
                        : '—'}
                    </span>
                  </p>
                  {hit.matched_snippet && (
                    <p className="mt-2 rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-2.5 text-xs text-[#D1FAE5]">
                      {hit.matched_snippet}
                    </p>
                  )}
                </div>

                {hit.invoice_id && (
                  <Link
                    href={`/invoices/${hit.invoice_id}`}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[#22C55E] px-3.5 py-2 text-xs font-semibold text-black transition hover:bg-[#4ADE80]"
                  >
                    Inspect <ArrowRight size={14} />
                  </Link>
                )}
              </div>
            </Card>
          ))
        )}
      </div>
    </Shell>
  );
}

export default function SearchPage() {
  return (
    <Suspense
      fallback={
        <Shell>
          <div className="py-20 text-center text-sm text-[#A7F3D0]">Loading search...</div>
        </Shell>
      }
    >
      <SearchContent />
    </Suspense>
  );
}

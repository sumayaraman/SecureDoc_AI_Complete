'use client';

import { useEffect, useState } from 'react';
import { Shell } from '../../components/shell';
import { Badge, Card } from '../../components/ui';
import { api, crossVerifyDocuments } from '../../lib/api';
import { GitCompare, CheckCircle2, AlertTriangle } from 'lucide-react';

export default function CrossVerifyPage() {
  const [docs, setDocs] = useState<any[]>([]);
  const [docA, setDocA] = useState<string>('');
  const [docB, setDocB] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    api('/documents')
      .then(res => {
        const eligible = (res.items || []).filter(
          (d: any) => d.status === 'PROCESSED' || d.status === 'NEEDS_REVIEW' || d.status === 'DUPLICATE'
        );
        setDocs(eligible);
        if (eligible.length >= 2) {
          setDocA(String(eligible[0].id));
          setDocB(String(eligible[1].id));
        } else if (eligible.length === 1) {
          setDocA(String(eligible[0].id));
        }
      })
      .catch(err => setErrorMsg(err.message || 'Failed to load documents'))
      .finally(() => setLoading(false));
  }, []);

  async function handleCompare() {
    if (!docA || !docB) {
      setErrorMsg('Please select two processed documents to cross-verify.');
      return;
    }
    setComparing(true);
    setErrorMsg('');
    setResult(null);
    try {
      const res = await crossVerifyDocuments(Number(docA), Number(docB));
      setResult(res);
    } catch (err: any) {
      setErrorMsg(err.message || 'Cross-verification failed');
    } finally {
      setComparing(false);
    }
  }

  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-indigo-600">Document Reconciliation</p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">PDF-to-PDF & PDF-to-Excel Cross-Verify</h1>
        <p className="mt-1 text-sm text-slate-500">
          Compare two extracted invoices across formats (e.g. a vendor PDF invoice against an internal Excel billing workbook) to flag discrepancies.
        </p>
      </div>

      <Card className="mt-6 p-6 border border-slate-200">
        {loading ? (
          <p className="text-sm text-slate-500">Loading documents...</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] items-end">
            <label className="text-xs">
              <span className="mb-1 block font-semibold text-slate-600">Document A (Reference)</span>
              <select
                value={docA}
                onChange={e => setDocA(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm bg-white"
              >
                <option value="">Select document A...</option>
                {docs.map(d => (
                  <option key={d.id} value={d.id}>
                    #{d.id} · {d.filename} ({d.status})
                  </option>
                ))}
              </select>
            </label>

            <label className="text-xs">
              <span className="mb-1 block font-semibold text-slate-600">Document B (Comparison)</span>
              <select
                value={docB}
                onChange={e => setDocB(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm bg-white"
              >
                <option value="">Select document B...</option>
                {docs.map(d => (
                  <option key={d.id} value={d.id}>
                    #{d.id} · {d.filename} ({d.status})
                  </option>
                ))}
              </select>
            </label>

            <button
              onClick={handleCompare}
              disabled={comparing || !docA || !docB}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <GitCompare size={16} />
              {comparing ? 'Comparing...' : 'Cross-Verify'}
            </button>
          </div>
        )}
      </Card>

      {errorMsg && (
        <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{errorMsg}</div>
      )}

      {result && (
        <Card className="mt-6 p-6 border border-slate-200 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              {result.match ? (
                <CheckCircle2 size={22} className="text-emerald-600" />
              ) : (
                <AlertTriangle size={22} className="text-amber-600" />
              )}
              <div>
                <h2 className="font-bold text-slate-900">
                  {result.match ? 'Documents Match Completely' : `${result.mismatch_count} Mismatch(es) Detected`}
                </h2>
                <p className="text-xs text-slate-500">
                  Comparing {result.document_a?.filename} vs {result.document_b?.filename}
                </p>
              </div>
            </div>
            <Badge tone={result.match ? 'green' : 'amber'}>
              {result.match ? 'MATCH' : 'DISCREPANCY'}
            </Badge>
          </div>

          {!result.match && result.mismatches?.length > 0 && (
            <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 overflow-hidden">
              {result.mismatches.map((m: any, idx: number) => (
                <div key={idx} className="p-4 bg-amber-50/40 text-xs space-y-1">
                  <div className="font-bold text-slate-900">{m.label}</div>
                  <p className="text-amber-900">{m.reason}</p>
                  <div className="flex flex-wrap gap-4 text-[11px] text-slate-600 pt-1">
                    <span>Doc A: <b>{JSON.stringify(m.value_a)}</b></span>
                    <span>Doc B: <b>{JSON.stringify(m.value_b)}</b></span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}
    </Shell>
  );
}

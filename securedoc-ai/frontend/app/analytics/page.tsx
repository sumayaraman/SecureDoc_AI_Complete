'use client';
import { useEffect, useState } from 'react';
import { Shell } from '../../components/shell';
import { Card } from '../../components/ui';
import { api } from '../../lib/api';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, AreaChart, Area, CartesianGrid } from 'recharts';

export default function Analytics() {
  const [o, setO] = useState<any>(null);
  const [s, setS] = useState<any>(null);

  useEffect(() => {
    Promise.all([api('/analytics/overview'), api('/analytics/spending')]).then(([a, b]) => {
      setO(a);
      setS(b);
    });
  }, []);

  if (!o || !s) {
    return (
      <Shell>
        <Card className="p-8 text-sm text-[#A7F3D0]">Loading analytics...</Card>
      </Shell>
    );
  }

  return (
    <Shell>
      <h1 className="text-2xl font-bold text-white">Analytics</h1>
      <p className="mt-1 text-sm text-[#A7F3D0]">Live analytics from your stored invoices.</p>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ['Total spending', `${Number(o.total_spending || 0).toLocaleString()}`],
          ['Invoices', o.invoice_count ?? 0],
          ['Vendors', o.vendors ?? 0],
          ['Pending review', o.pending_review ?? 0],
        ].map(x => (
          <Card key={String(x[0])} className="p-5">
            <p className="text-sm text-[#6EE7B7]/80">{x[0]}</p>
            <p className="mt-2 text-2xl font-bold text-white">{x[1]}</p>
          </Card>
        ))}
      </div>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="font-bold text-white">Spending by date</h2>
          <div className="mt-5 h-72 rounded-xl border border-[#22C55E]/40 bg-black p-3">
            <ResponsiveContainer>
              <AreaChart data={s.by_date || []}>
                <CartesianGrid stroke="rgba(34, 197, 94, 0.16)" strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke="#6EE7B7" tick={{ fill: '#A7F3D0', fontSize: 12 }} />
                <YAxis stroke="#6EE7B7" tick={{ fill: '#A7F3D0', fontSize: 12 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#052E16',
                    borderColor: '#22C55E',
                    borderRadius: '12px',
                    color: '#FFFFFF',
                  }}
                  itemStyle={{ color: '#4ADE80' }}
                  labelStyle={{ color: '#D1FAE5' }}
                />
                <Area type="monotone" dataKey="amount" stroke="#22C55E" strokeWidth={2} fill="rgba(34, 197, 94, 0.25)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card className="p-5">
          <h2 className="font-bold text-white">Top vendors</h2>
          <div className="mt-5 h-72 rounded-xl border border-[#22C55E]/40 bg-black p-3">
            <ResponsiveContainer>
              <BarChart data={s.by_vendor || []} layout="vertical">
                <CartesianGrid stroke="rgba(34, 197, 94, 0.16)" strokeDasharray="3 3" />
                <XAxis type="number" stroke="#6EE7B7" tick={{ fill: '#A7F3D0', fontSize: 12 }} />
                <YAxis type="category" dataKey="vendor" width={120} stroke="#6EE7B7" tick={{ fill: '#A7F3D0', fontSize: 12 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#052E16',
                    borderColor: '#22C55E',
                    borderRadius: '12px',
                    color: '#FFFFFF',
                  }}
                  itemStyle={{ color: '#4ADE80' }}
                  labelStyle={{ color: '#D1FAE5' }}
                />
                <Bar dataKey="amount" fill="#4ADE80" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </Shell>
  );
}

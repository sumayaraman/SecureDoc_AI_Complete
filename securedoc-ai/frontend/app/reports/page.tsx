'use client';
import { Shell } from '../../components/shell';
import { Card } from '../../components/ui';
import { downloadBlob } from '../../lib/api';

export default function Reports() {
  return (
    <Shell>
      <h1 className="text-2xl font-bold text-white">Reports & exports</h1>
      <p className="mt-1 text-sm text-[#A7F3D0]">Export the live invoice data from your workspace.</p>
      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <Card className="p-6">
          <h2 className="font-bold text-white">Invoice dataset</h2>
          <p className="mt-2 text-sm text-[#A7F3D0]">
            Download all invoices with financial fields, status and confidence.
          </p>
          <div className="mt-5 flex gap-2">
            <button
              onClick={() => downloadBlob('/reports/export.csv', 'securedoc-invoices.csv')}
              className="rounded-xl border border-[#22C55E] bg-transparent px-4 py-2 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
            >
              CSV
            </button>
            <button
              onClick={() => downloadBlob('/reports/export.xlsx', 'securedoc-invoices.xlsx')}
              className="rounded-xl bg-[#22C55E] px-4 py-2 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
            >
              Excel
            </button>
          </div>
        </Card>
        <Card className="p-6">
          <h2 className="font-bold text-white">PDF reports</h2>
          <p className="mt-2 text-sm text-[#A7F3D0]">
            Generate a shareable invoice report for your current workspace.
          </p>
          <button
            onClick={() => downloadBlob('/reports/export.pdf', 'securedoc-invoice-report.pdf')}
            className="mt-5 rounded-xl border border-[#22C55E] bg-transparent px-4 py-2 text-sm font-semibold text-[#4ADE80] transition hover:bg-[#022C22]"
          >
            PDF
          </button>
        </Card>
      </div>
    </Shell>
  );
}

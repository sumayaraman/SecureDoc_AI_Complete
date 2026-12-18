import Link from 'next/link';
import { ArrowRight, CheckCircle2, FileText, ShieldCheck, BarChart3, Sparkles, LockKeyhole } from 'lucide-react';

export default function Home() {
  return (
    <div className="min-h-screen bg-black text-[#D1FAE5]">
      <nav className="mx-auto flex max-w-7xl items-center justify-between border-b border-[#16A34A]/35 px-6 py-5">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-[#22C55E] text-black">
            <ShieldCheck size={19} />
          </div>
          <b className="text-white">SecureDoc AI</b>
        </div>
        <div className="hidden gap-7 text-sm text-[#A7F3D0] md:flex">
          <a href="#workflow" className="hover:text-[#4ADE80]">How it works</a>
          <a href="#features" className="hover:text-[#4ADE80]">Features</a>
          <a href="#security" className="hover:text-[#4ADE80]">Security</a>
        </div>
        <Link
          href="/register"
          className="rounded-xl bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-black transition hover:bg-[#4ADE80]"
        >
          Open demo
        </Link>
      </nav>

      <section className="mx-auto max-w-7xl px-6 pb-20 pt-14 lg:pt-24">
        <div className="max-w-3xl">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#22C55E]/60 bg-[#052E16] px-3 py-1.5 text-xs font-semibold text-[#4ADE80]">
            <Sparkles size={14} /> Private AI-powered document intelligence
          </div>
          <h1 className="text-5xl font-bold tracking-tight text-white sm:text-6xl">
            Turn documents into <span className="text-[#4ADE80]">business intelligence.</span>
          </h1>
          <p className="mt-6 max-w-2xl text-lg leading-8 text-[#D1FAE5]">
            SecureDoc AI extracts, validates, organizes, and analyzes your business documents—so your team spends less time entering data and more time making decisions.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link
              href="/register"
              className="inline-flex items-center rounded-xl bg-[#22C55E] px-5 py-3 font-semibold text-black transition hover:bg-[#4ADE80]"
            >
              Get started <ArrowRight size={17} className="ml-2" />
            </Link>
            <a
              href="#workflow"
              className="rounded-xl border border-[#22C55E] bg-transparent px-5 py-3 font-semibold text-[#4ADE80] transition hover:bg-[#052E16]"
            >
              View workflow
            </a>
          </div>
        </div>

        <div className="mt-16 rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-4 shadow-soft">
          <div className="rounded-xl border border-[#22C55E]/60 bg-[#022C22] p-5">
            <div className="mb-5 flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-[#4ADE80]">DEMO WORKSPACE</div>
                <h2 className="mt-1 text-xl font-bold text-white">Acme Trading Ltd.</h2>
              </div>
              <div className="rounded-full bg-[#22C55E] px-3 py-1 text-xs font-bold text-black">All systems healthy</div>
            </div>
            <div className="grid gap-3 sm:grid-cols-4">
              <Stat n="1,284" l="Documents" />
              <Stat n="USD 8.42M" l="Total spending" />
              <Stat n="96" l="Vendors" />
              <Stat n="12" l="Needs review" />
            </div>
            <div className="mt-4 grid gap-4 lg:grid-cols-3">
              <div className="h-44 rounded-xl border border-[#22C55E]/40 bg-[#052E16] p-4 lg:col-span-2">
                <div className="text-sm font-semibold text-white">Monthly spending</div>
                <div className="mt-6 flex h-24 items-end gap-2">
                  {[30, 42, 38, 55, 50, 68, 62, 82, 72, 88, 76, 94].map((h, i) => (
                    <div key={i} className="flex-1 rounded-t-md bg-[#22C55E]/80" style={{ height: `${h}%` }} />
                  ))}
                </div>
              </div>
              <div className="h-44 rounded-xl border border-[#22C55E]/40 bg-[#052E16] p-4">
                <div className="text-sm font-semibold text-white">Processing status</div>
                {[
                  ['Processed', '72%'],
                  ['Review', '14%'],
                  ['Failed', '4%'],
                  ['Duplicate', '10%'],
                ].map(([a, b]) => (
                  <div key={a} className="mt-3 flex justify-between text-xs text-[#D1FAE5]">
                    <span>{a}</span>
                    <b className="text-[#4ADE80]">{b}</b>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="workflow" className="border-t border-[#16A34A]/35 bg-black py-20">
        <div className="mx-auto max-w-7xl px-6">
          <p className="text-sm font-bold text-[#4ADE80]">ONE COMPLETE WORKFLOW</p>
          <h2 className="mt-2 text-3xl font-bold text-white">From messy documents to trusted data.</h2>
          <div className="mt-10 grid gap-4 md:grid-cols-4">
            {[
              ['1', 'Upload', 'Drop invoices in one place.'],
              ['2', 'Extract', 'AI turns documents into structured fields.'],
              ['3', 'Validate', 'Rules catch calculation and duplicate issues.'],
              ['4', 'Analyze', 'Search, report, and ask questions.'],
            ].map(([n, t, d]) => (
              <div className="rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-6 shadow-soft" key={n}>
                <div className="grid h-9 w-9 place-items-center rounded-full bg-[#22C55E] text-sm font-bold text-black">{n}</div>
                <h3 className="mt-5 font-bold text-white">{t}</h3>
                <p className="mt-2 text-sm leading-6 text-[#A7F3D0]">{d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="features" className="mx-auto max-w-7xl border-t border-[#16A34A]/35 px-6 py-20">
        <h2 className="text-3xl font-bold text-white">Everything your finance workflow needs.</h2>
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[
            [FileText, 'AI document extraction', 'Structured invoice data with confidence indicators.'],
            [CheckCircle2, 'Smart validation', 'Deterministic checks for totals, fields, and duplicates.'],
            [BarChart3, 'Business analytics', 'Spending trends, vendors, products, and status.'],
            [Sparkles, 'AI assistant', 'Ask questions using your organization’s stored data.'],
            [LockKeyhole, 'Private storage', 'Organization-aware access and private document handling.'],
            [ShieldCheck, 'Audit-ready workflow', 'Review history and activity records.'],
          ].map(([Icon, t, d]: any) => (
            <div className="rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-6 shadow-soft" key={t}>
              <Icon size={22} className="text-[#4ADE80]" />
              <h3 className="mt-4 font-bold text-white">{t}</h3>
              <p className="mt-2 text-sm leading-6 text-[#A7F3D0]">{d}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="security" className="border-t border-[#16A34A]/35 bg-black py-16 text-[#D1FAE5]">
        <div className="mx-auto max-w-7xl px-6">
          <h2 className="text-3xl font-bold text-white">Built with a security-conscious architecture.</h2>
          <p className="mt-3 max-w-2xl text-[#A7F3D0]">
            Private documents, organization-level isolation, server-side authorization, audit logging, controlled AI access, and environment-based secrets are core design principles.
          </p>
        </div>
      </section>
    </div>
  );
}

function Stat({ n, l }: { n: string; l: string }) {
  return (
    <div className="rounded-xl border border-[#22C55E]/70 bg-[#052E16] p-4 shadow-soft">
      <div className="text-xl font-bold text-white">{n}</div>
      <div className="mt-1 text-xs text-[#6EE7B7]/80">{l}</div>
    </div>
  );
}

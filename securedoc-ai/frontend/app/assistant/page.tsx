'use client';
import { useState } from 'react';
import { Shell } from '../../components/shell';
import { Card } from '../../components/ui';
import { api } from '../../lib/api';

export default function Assistant() {
  const [q, setQ] = useState(''),
    [messages, setMessages] = useState<any[]>([]),
    [busy, setBusy] = useState(false);
  async function ask(question = q) {
    if (!question.trim()) return;
    setMessages(m => [...m, { role: 'user', text: question }]);
    setQ('');
    setBusy(true);
    try {
      const d = await api('/assistant/query', { method: 'POST', body: JSON.stringify({ question }) });
      setMessages(m => [...m, { role: 'assistant', text: d.answer }]);
    } catch (e: any) {
      setMessages(m => [...m, { role: 'assistant', text: e.message }]);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Shell>
      <div>
        <p className="text-sm font-medium text-[#4ADE80]">SecureDoc AI</p>
        <h1 className="mt-1 text-2xl font-bold text-white">Business assistant</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">Ask questions about your organization's stored invoice data.</p>
      </div>
      <Card className="mt-6 flex min-h-[560px] flex-col p-5">
        <div className="flex-1 space-y-4 overflow-auto">
          {!messages.length && (
            <div className="mx-auto max-w-lg py-16 text-center">
              <div className="text-lg font-bold text-white">What would you like to know?</div>
              <p className="mt-2 text-sm text-[#A7F3D0]">Try one of these questions.</p>
              <div className="mt-5 grid gap-2 text-left sm:grid-cols-2">
                {['How much did we spend?', 'Show our top vendors', 'How many invoices are pending review?'].map(x => (
                  <button
                    key={x}
                    onClick={() => ask(x)}
                    className="rounded-xl border border-[#22C55E] bg-[#022C22] p-3 text-sm text-[#D1FAE5] transition hover:border-[#4ADE80] hover:bg-[#052E16]"
                  >
                    {x}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m, i) => (
            <div
              key={i}
              className={
                m.role === 'user'
                  ? 'ml-auto max-w-xl rounded-xl border border-[#4ADE80] bg-[#22C55E] p-4 text-sm font-medium text-black'
                  : 'max-w-xl rounded-xl border border-[#22C55E] bg-[#022C22] p-4 text-sm text-[#D1FAE5]'
              }
            >
              {m.text}
            </div>
          ))}
          {busy && (
            <div className="max-w-xl rounded-xl border border-[#22C55E]/60 bg-[#022C22] p-4 text-sm text-[#A7F3D0]">
              Querying your stored data...
            </div>
          )}
        </div>
        <form
          onSubmit={e => {
            e.preventDefault();
            ask();
          }}
          className="mt-5 flex gap-2 border-t border-[#22C55E]/35 pt-4"
        >
          <input
            value={q}
            onChange={e => setQ(e.target.value)}
            placeholder="Ask about spending, vendors or invoices..."
            className="flex-1 rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-3 text-sm text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
          />
          <button
            disabled={busy}
            className="rounded-xl bg-[#22C55E] px-5 text-sm font-semibold text-black transition hover:bg-[#4ADE80] disabled:opacity-50"
          >
            Ask
          </button>
        </form>
      </Card>
    </Shell>
  );
}

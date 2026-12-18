'use client';
import Link from 'next/link';
import { Search, Bell, Plus, Menu } from 'lucide-react';
import { FormEvent, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from './ui';
import { api } from '../lib/api';

export function Header() {
  const [notes, setNotes] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const r = useRouter();

  useEffect(() => {
    api('/notifications').then(d => setNotes(d.items || [])).catch(() => {});
  }, []);

  function onSearchSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    r.push(trimmed ? `/search?q=${encodeURIComponent(trimmed)}` : '/search');
  }

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-[#16A34A]/35 bg-black/95 px-4 backdrop-blur sm:px-6">
      <Link href="/dashboard" className="font-bold text-white lg:hidden">
        SecureDoc AI
      </Link>
      <form onSubmit={onSearchSubmit} className="relative hidden w-full max-w-md md:block">
        <Search className="absolute left-3 top-2.5 text-[#6EE7B7]/75" size={18} />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search invoices, suppliers, line items..."
          aria-label="Global document and invoice search"
          className="w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] py-2.5 pl-10 pr-4 text-sm text-white placeholder-[#6EE7B7]/60 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
        />
      </form>
      <div className="ml-auto flex items-center gap-2">
        <div className="relative">
          <button
            onClick={() => setOpen(!open)}
            aria-label="Notifications"
            className="relative rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-2.5 text-[#A7F3D0] transition hover:border-[#4ADE80] hover:text-white focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
          >
            <Bell size={19} />
            {notes.some(n => !n.read) && <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-[#4ADE80]" />}
          </button>
          {open && (
            <div className="absolute right-0 mt-2 w-80 rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-3 text-[#D1FAE5] shadow-glow">
              {notes.length ? (
                notes.slice(0, 5).map(n => (
                  <div key={n.id} className="border-b border-[#22C55E]/30 p-3 last:border-0">
                    <b className="text-sm text-white">{n.title}</b>
                    <p className="text-xs text-[#A7F3D0]">{n.message}</p>
                  </div>
                ))
              ) : (
                <p className="p-4 text-sm text-[#6EE7B7]/75">No notifications.</p>
              )}
            </div>
          )}
        </div>
        <Button className="hidden sm:flex" onClick={() => r.push('/upload')}>
          <Plus size={16} className="mr-1.5" />
          Upload
        </Button>
        <button
          className="rounded-xl border border-[#22C55E]/50 bg-[#022C22] p-2.5 text-[#4ADE80] lg:hidden"
          aria-label="Documents"
          onClick={() => r.push('/documents')}
        >
          <Menu size={19} />
        </button>
      </div>
    </header>
  );
}

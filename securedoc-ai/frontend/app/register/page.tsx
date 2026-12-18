'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { api } from '../../lib/api';

export default function Register() {
  const [name, setName] = useState(''),
    [email, setEmail] = useState(''),
    [password, setPassword] = useState(''),
    [org, setOrg] = useState(''),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const r = useRouter();
  async function submit(e: any) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const d = await api('/auth/register', {
        method: 'POST',
        body: JSON.stringify({ name, email, password, organization_name: org || 'My Organization' }),
      });
      localStorage.setItem('securedoc_token', d.token);
      r.push('/dashboard');
    } catch (e: any) {
      setError(e.message || 'Registration failed');
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="grid min-h-screen place-items-center bg-black p-6 text-[#D1FAE5]">
      <form
        onSubmit={submit}
        className="w-full max-w-md rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] p-8 shadow-soft"
      >
        <h1 className="text-2xl font-bold text-white">Create your workspace</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">Start with a private SecureDoc AI workspace.</p>
        {[
          ['Name', name, setName, 'text'],
          ['Email', email, setEmail, 'email'],
          ['Organization', org, setOrg, 'text'],
          ['Password', password, setPassword, 'password'],
        ].map(([l, v, s, t]: any) => (
          <label key={l} className="mt-4 block text-sm font-medium text-[#D1FAE5]">
            {l}
            <input
              required
              type={t}
              className="mt-2 w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-3 text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
              value={v}
              onChange={e => s(e.target.value)}
            />
          </label>
        ))}
        {error && (
          <p className="mt-3 rounded-xl border border-[#EF4444] bg-[#EF4444]/20 p-3 text-sm text-[#FCA5A5]">{error}</p>
        )}
        <button
          disabled={busy}
          className="mt-6 w-full rounded-xl bg-[#22C55E] p-3 font-semibold text-black transition hover:bg-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80] disabled:opacity-60"
        >
          {busy ? 'Creating workspace...' : 'Create account'}
        </button>
        {busy && (
          <p className="mt-2 animate-pulse text-center text-xs text-[#6EE7B7]/80">
            Connecting to server. Free-tier backends may take up to a minute to wake up...
          </p>
        )}
        <p className="mt-5 text-center text-sm text-[#A7F3D0]">
          Already registered?{' '}
          <Link className="font-semibold text-[#4ADE80] hover:underline" href="/login">
            Sign in
          </Link>
        </p>
      </form>
    </main>
  );
}

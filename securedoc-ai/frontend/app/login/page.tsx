'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { ShieldCheck } from 'lucide-react';
import { api } from '../../lib/api';

export default function Login() {
  const [email, setEmail] = useState(''),
    [password, setPassword] = useState(''),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const r = useRouter();
  async function submit(e: any) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const d = await api('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
      localStorage.setItem('securedoc_token', d.token);
      r.push('/dashboard');
    } catch (e: any) {
      setError(e.message || 'Login failed');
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
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-[#22C55E] text-black">
            <ShieldCheck size={20} />
          </div>
          <div>
            <b className="text-white">SecureDoc AI</b>
            <p className="text-xs text-[#6EE7B7]/75">Private document intelligence</p>
          </div>
        </div>
        <h1 className="mt-8 text-2xl font-bold text-white">Welcome back</h1>
        <p className="mt-1 text-sm text-[#A7F3D0]">Sign in to your workspace.</p>
        <label className="mt-6 block text-sm font-medium text-[#D1FAE5]">
          Email
          <input
            className="mt-2 w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-3 text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
            value={email}
            onChange={e => setEmail(e.target.value)}
          />
        </label>
        <label className="mt-4 block text-sm font-medium text-[#D1FAE5]">
          Password
          <input
            type="password"
            className="mt-2 w-full rounded-xl border border-[#22C55E]/70 bg-[#022C22] p-3 text-white placeholder-[#6EE7B7]/50 focus:border-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80]"
            value={password}
            onChange={e => setPassword(e.target.value)}
          />
        </label>
        {error && (
          <p className="mt-3 rounded-xl border border-[#EF4444] bg-[#EF4444]/20 p-3 text-sm text-[#FCA5A5]">{error}</p>
        )}
        <button
          disabled={busy}
          className="mt-6 w-full rounded-xl bg-[#22C55E] p-3 font-semibold text-black transition hover:bg-[#4ADE80] focus:outline-none focus:ring-2 focus:ring-[#4ADE80] disabled:opacity-60"
        >
          {busy ? 'Signing in...' : 'Sign in'}
        </button>
        {busy && (
          <p className="mt-2 animate-pulse text-center text-xs text-[#6EE7B7]/80">
            Connecting to server. Free-tier backends may take up to a minute to wake up...
          </p>
        )}
        <p className="mt-5 text-center text-sm text-[#A7F3D0]">
          New here?{' '}
          <Link className="font-semibold text-[#4ADE80] hover:underline" href="/register">
            Create an account
          </Link>
        </p>
        <div className="mt-5 rounded-xl border border-[#22C55E]/40 bg-[#022C22] p-3 text-xs text-[#A7F3D0]">
          Use your registered organization email and password to sign in.
        </div>
      </form>
    </main>
  );
}

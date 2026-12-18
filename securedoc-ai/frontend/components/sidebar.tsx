'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  LayoutDashboard,
  FileText,
  Receipt,
  UploadCloud,
  Search,
  GitCompare,
  BarChart3,
  FileBarChart,
  MessageSquare,
  Settings,
  ShieldCheck,
  LogOut,
} from 'lucide-react';

const groups = [
  {
    label: 'Workspace',
    items: [
      ['Overview', '/dashboard', LayoutDashboard],
      ['Documents', '/documents', FileText],
      ['Invoices', '/invoices', Receipt],
      ['Upload', '/upload', UploadCloud],
      ['Search', '/search', Search],
      ['Cross-Verify', '/cross-verify', GitCompare],
      ['Analytics', '/analytics', BarChart3],
      ['Reports', '/reports', FileBarChart],
      ['AI Assistant', '/assistant', MessageSquare],
    ],
  },
  {
    label: 'Manage',
    items: [['Settings', '/settings', Settings]],
  },
];

export function Sidebar() {
  const path = usePathname();
  function logout() {
    localStorage.removeItem('securedoc_token');
    location.href = '/login';
  }
  return (
    <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white lg:flex lg:flex-col">
      <div className="px-6 py-6">
        <Link href="/dashboard" className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-white">
            <ShieldCheck size={19} />
          </div>
          <div>
            <div className="font-bold tracking-tight">SecureDoc AI</div>
            <div className="text-[11px] text-slate-400">Document intelligence</div>
          </div>
        </Link>
      </div>
      <nav className="flex-1 px-3">
        {groups.map(g => (
          <div key={g.label} className="mb-6">
            <div className="px-3 pb-2 text-[11px] font-bold uppercase tracking-wider text-slate-400">{g.label}</div>
            {g.items.map(([name, href, Icon]: any) => (
              <Link
                key={name}
                href={href}
                className={`mb-1 flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium ${
                  path === href.split('?')[0] ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                <Icon size={18} />
                {name}
              </Link>
            ))}
          </div>
        ))}
      </nav>
      <button onClick={logout} className="m-4 flex items-center gap-2 rounded-xl border p-3 text-sm text-slate-600 hover:bg-slate-50">
        <LogOut size={16} /> Sign out
      </button>
    </aside>
  );
}

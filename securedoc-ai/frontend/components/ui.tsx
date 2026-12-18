'use client';
import { HTMLAttributes, ButtonHTMLAttributes, ReactNode } from 'react';

export function Card({ children, className = '', ...props }: HTMLAttributes<HTMLDivElement> & { children: ReactNode }) {
  return (
    <div
      className={`rounded-xl border border-[#22C55E] bg-gradient-to-br from-[#052E16] to-[#064E3B] text-[#D1FAE5] shadow-soft ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}

export function Badge({
  children,
  tone = 'slate',
  className = '',
  ...props
}: HTMLAttributes<HTMLSpanElement> & {
  children: ReactNode;
  tone?: 'green' | 'amber' | 'red' | 'blue' | 'purple' | 'slate';
}) {
  const c =
    {
      green: 'bg-[#22C55E] text-black',
      amber: 'bg-[#F59E0B] text-black',
      red: 'bg-[#EF4444] text-white',
      blue: 'bg-[#38BDF8] text-black',
      purple: 'bg-[#A855F7] text-white',
      slate: 'bg-[#9CA3AF] text-black',
    }[tone] || 'bg-[#9CA3AF] text-black';
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-bold ${c} ${className}`} {...props}>
      {children}
    </span>
  );
}

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode;
  variant?: 'primary' | 'outline';
  size?: 'sm' | 'md';
}) {
  return (
    <button
      className={`inline-flex items-center justify-center rounded-xl ${
        size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-4 py-2.5 text-sm'
      } font-semibold transition focus:outline-none focus:ring-2 focus:ring-[#4ADE80] disabled:opacity-50 ${
        variant === 'primary'
          ? 'bg-[#22C55E] text-black hover:bg-[#4ADE80]'
          : 'border border-[#22C55E] bg-transparent text-[#4ADE80] hover:bg-[#064E3B]/70'
      } ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

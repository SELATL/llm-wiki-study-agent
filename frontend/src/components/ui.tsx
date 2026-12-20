import type { ReactNode } from 'react';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';

export type Tone = 'slate' | 'violet' | 'amber' | 'emerald' | 'rose' | 'blue' | 'orange';

const TONE: Record<Tone, string> = {
  slate: 'bg-slate-100 text-slate-700 ring-slate-200',
  violet: 'bg-violet-100 text-violet-700 ring-violet-200',
  amber: 'bg-amber-100 text-amber-800 ring-amber-200',
  emerald: 'bg-emerald-100 text-emerald-700 ring-emerald-200',
  rose: 'bg-rose-50 text-rose-700 ring-rose-200',
  blue: 'bg-blue-50 text-blue-700 ring-blue-200',
  orange: 'bg-orange-50 text-orange-700 ring-orange-200',
};

export function Badge({ tone = 'slate', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONE[tone]}`}
    >
      {children}
    </span>
  );
}

export function GradingBadge({ status }: { status: 'graded' | 'manual_review_required' | null }) {
  if (status === 'graded') return <Badge tone="emerald">graded</Badge>;
  if (status === 'manual_review_required') return <Badge tone="amber">manual_review_required</Badge>;
  return null;
}

export function ErrorNotice({
  info,
  error,
  className = '',
}: {
  info?: ErrorInfo;
  error?: unknown;
  className?: string;
}) {
  const e = info ?? toErrorInfo(error);
  return (
    <div role="alert" className={`rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 ${className}`}>
      <div className="font-medium">
        {e.status ? `${e.status} · ` : ''}
        <code className="font-mono text-xs">{e.code}</code>
      </div>
      <div className="mt-1 leading-6">{e.message}</div>
    </div>
  );
}

export function Spinner({ className = '' }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-slate-700 ${className}`}
    />
  );
}

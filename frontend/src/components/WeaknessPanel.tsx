import type { ReactNode } from 'react';
import type { WikiSnapshot } from '../api';
import type { Feedback } from '../lib/feedback';
import { KINDS, kindOf, liveWikiRows, type Kind, type KindKey, type WikiRow } from '../lib/kinds';
import type { Resource } from '../lib/useResource';
import { Badge, ErrorNotice, Spinner } from './ui';

const SUMMARY_PER_KIND = 3;

interface ExamIssue {
  kind: KindKey;
  issue_id: string;
  title: string;
  questions: string[];
}

/** The issues a feedback names, one per kind and issue id, with the questions that raised them. */
function examIssues(feedback: Feedback): ExamIssue[] {
  const byKey = new Map<string, ExamIssue>();
  for (const item of feedback.items) {
    for (const i of item.issues ?? []) {
      const kind = kindOf(i.kind);
      if (!kind) continue;
      const key = `${kind.key}:${i.issue_id}`;
      const found = byKey.get(key) ?? { kind: kind.key, issue_id: i.issue_id, title: i.title, questions: [] };
      if (!found.questions.includes(item.question_id)) found.questions.push(item.question_id);
      byKey.set(key, found);
    }
  }
  return [...byKey.values()];
}

function WikiStats({ row }: { row: WikiRow | undefined }) {
  if (!row) return <span className="text-slate-400">위키 미반영</span>;
  return (
    <>
      <span className="tabular-nums">
        누적 {row.count}회 · 제출 {row.distinct_submission_count}건{row.chats.length ? ` · 대화 ${row.chats.length}건` : ''}
      </span>
      {row.is_recurring ? <Badge tone="amber">반복</Badge> : null}
      {row.status === 'resolved' ? <Badge tone="emerald">해결됨</Badge> : null}
    </>
  );
}

export function WeaknessPanel({
  feedback,
  wiki,
  onOpenWiki,
}: {
  feedback: Feedback | null;
  wiki: Resource<WikiSnapshot>;
  onOpenWiki: () => void;
}) {
  const rows = wiki.data ? liveWikiRows(wiki.data) : [];
  const issues = feedback ? examIssues(feedback) : [];
  const fromExam = issues.length > 0;

  return (
    <section aria-labelledby="weakness-heading" className="rounded-3xl border border-slate-200 p-5">
      <header className="flex items-start justify-between gap-3">
        <div>
          <h2 id="weakness-heading" className="font-semibold text-slate-900">
            {fromExam ? '이번 시험에서 드러난 약점' : '과목 약점 요약'}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {fromExam
              ? '채점 피드백이 기록한 항목과 약점 위키의 누적 기록입니다.'
              : feedback
                ? '이번 채점에서 기록된 약점이 없어 과목 전체의 미해결 약점을 보여 드려요.'
                : '아직 채점 결과가 없어 과목 전체의 미해결 약점을 보여 드려요.'}
          </p>
        </div>
        {wiki.loading ? <Spinner /> : null}
      </header>

      {wiki.error ? <ErrorNotice info={wiki.error} className="mt-4" /> : null}

      <div className="mt-4 space-y-4">
        {fromExam
          ? KINDS.map((k) => {
              const own = issues.filter((i) => i.kind === k.key);
              if (own.length === 0) return null;
              return (
                <KindGroup key={k.key} kind={k} count={own.length}>
                  {own.map((i) => (
                    <li key={i.issue_id} className="py-2.5">
                      <div className="text-sm font-medium text-slate-900">{i.title}</div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                        <span className="font-mono">{i.questions.join(' · ')}</span>
                        <span aria-hidden className="text-slate-300">|</span>
                        <WikiStats row={rows.find((r) => r.kind === i.kind && r.issue_id === i.issue_id)} />
                      </div>
                    </li>
                  ))}
                </KindGroup>
              );
            })
          : KINDS.map((k) => {
              const own = rows.filter((r) => r.kind === k.key && r.status === 'open');
              return (
                <KindGroup key={k.key} kind={k} count={own.length}>
                  {own.slice(0, SUMMARY_PER_KIND).map((r) => (
                    <li key={r.issue_id} className="flex items-center justify-between gap-3 py-2">
                      <span className="min-w-0 truncate text-sm text-slate-800" title={r.title}>
                        {r.title}
                      </span>
                      <span className="flex shrink-0 items-center gap-1.5 text-xs text-slate-500">
                        <span className="tabular-nums">{r.count + r.chats.length}회</span>
                        {r.is_recurring ? <Badge tone="amber">반복</Badge> : null}
                      </span>
                    </li>
                  ))}
                  {own.length === 0 && wiki.data ? (
                    <li className="py-2 text-xs text-slate-400">기록된 항목이 없습니다.</li>
                  ) : null}
                </KindGroup>
              );
            })}
      </div>

      <button
        type="button"
        onClick={onOpenWiki}
        className="mt-4 rounded-full px-3 py-1.5 text-sm font-medium text-blue-700 transition hover:bg-blue-50"
      >
        약점 위키에서 전체 보기 →
      </button>
    </section>
  );
}

function KindGroup({ kind: k, count, children }: { kind: Kind; count: number; children: ReactNode }) {
  return (
    <div className={`rounded-2xl px-4 py-3 ${k.card}`}>
      <div className={`flex items-center justify-between text-sm font-semibold ${k.text}`}>
        <span>{k.label}</span>
        <span className="tabular-nums">{count}</span>
      </div>
      <ul className="mt-1 divide-y divide-black/5">{children}</ul>
    </div>
  );
}

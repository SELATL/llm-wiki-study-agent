import { useMemo, useState } from 'react';
import { getWiki, getInterviewIssues, setPriority, type Priority } from '../api';
import { Badge, ErrorNotice, Spinner } from '../components/ui';
import { KINDS, liveWikiRows, type KindKey, type WikiRow } from '../lib/kinds';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';
import { useResource } from '../lib/useResource';

type Status = 'open' | 'resolved';

const PRIORITIES: { key: Priority; label: string; hint: string }[] = [
  { key: 'high', label: '상', hint: '시험에 자주 내기' },
  { key: 'medium', label: '중', hint: '보통으로 내기' },
  { key: 'low', label: '하', hint: '시험에 덜 내기' },
];

const SIGNALS = { wrong_claim: '잘못 알고 있던 것', said_confused: '헷갈린다고 한 것', asked_again: '다시 물어본 것' };

export function WeaknessWiki({ course }: { course: string }) {
  const [status, setStatus] = useState<Status>('open');
  const [reload, setReload] = useState(0);
  const { data: wiki, error, loading } = useResource(course, () => getWiki(course), reload);

  const interviews = useResource(course, () => getInterviewIssues(course), reload);
  const issues = interviews.data?.filter(i => (i.priority === 'low') === (status === 'resolved')) ?? [];
  const rows = useMemo<WikiRow[]>(
    () => (wiki ? liveWikiRows(wiki).filter((r) => r.status === status) : []),
    [wiki, status],
  );

  const [saving, setSaving] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<ErrorInfo | null>(null);
  async function rate(row: WikiRow, priority: Priority) {
    if (row.priority === priority) return;
    setSaveError(null);
    setSaving(row.issue_id);
    try {
      await setPriority(course, row.issue_id, priority);
    } catch (e) {
      setSaveError(toErrorInfo(e));
    }
    setReload((n) => n + 1);
    setSaving(null);
  }

  const countOf = (key: KindKey) => rows.filter((r) => r.kind === key).length;

  return (
    <div className="mx-auto max-w-5xl px-8 py-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900">약점 위키</h1>
          <p className="mt-2 text-sm text-slate-500">
            복습할 항목이 {rows.length + issues.length}개 있어요. 채점과 대화에서 여러 번 드러난 것부터 확인해 보세요.
          </p>
        </div>
        <div role="group" aria-label="위키 상태" className="flex rounded-full bg-slate-100 p-1 text-sm">
          {(['open', 'resolved'] as Status[]).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStatus(s)}
              aria-pressed={status === s}
              className={`rounded-full px-4 py-1.5 transition ${
                status === s ? 'bg-white font-semibold shadow-sm' : 'text-slate-500'
              }`}
            >
              {s === 'open' ? '미해결 open' : '해결 resolved'}
            </button>
          ))}
        </div>
      </div>

      {interviews.error && <ErrorNotice info={interviews.error}/>}
      {!!issues.length && <section className="mt-6 space-y-3">
        <h2 className="font-semibold">인터뷰 약점</h2>
        {issues.map(i => <details key={i.goal} className="rounded-2xl border border-slate-200 p-4 text-sm">
          <summary className="cursor-pointer font-medium">{i.goal} · {i.history.length}회</summary>
          {[...i.history].reverse().map((h, n) => <div key={n} className="mt-3 space-y-1 break-words border-t border-slate-100 pt-3">
            <p>“{h.student}”</p><p>확인된 이해 · {h.understood}</p><p>아직 확인할 지점 · {h.remaining}</p>
            <p>도움과 상태 · {h.support}</p><p>다음 질문 · {h.next_question}</p>
            <p className="text-xs text-slate-500">{h.path} · {h.evidence.locator} · 턴 {h.turn} · {h.evidence.quote}</p>
          </div>)}
        </details>)}
      </section>}
      {error ? (
        <div className="mt-6 flex items-start justify-between gap-4">
          <ErrorNotice info={error} className="flex-1" />
          <button
            type="button"
            onClick={() => setReload((n) => n + 1)}
            className="rounded-full border border-slate-300 px-4 py-2 text-sm hover:bg-slate-50"
          >
            다시 시도
          </button>
        </div>
      ) : null}

      <div className="mt-8 grid grid-cols-3 gap-4">
        {KINDS.map((k) => (
          <div key={k.key} className={`rounded-3xl p-6 ${k.card}`}>
            <div className={`text-sm font-semibold ${k.text}`}>{k.label}</div>
            <div className={`mt-6 text-4xl font-bold tabular-nums ${k.text}`}>
              {String(countOf(k.key)).padStart(2, '0')}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-10 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold text-slate-900">복습 목록</h2>
          <Badge>{rows.length}</Badge>
        </div>
        {loading ? <Spinner /> : null}
      </div>

      <p className="mt-1 text-sm text-slate-500">복습 필요도가 상이면 시험에 먼저 나오고, 하이면 덜 나와요. 고른 강의에 있는 내용만 나옵니다.</p>
      {saveError ? <ErrorNotice info={saveError} className="mt-3" /> : null}

      <div className="mt-4 overflow-hidden rounded-3xl border border-slate-200">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-5 py-3 text-left font-medium">분류</th>
              <th className="px-5 py-3 text-left font-medium">학습 항목</th>
              <th className="whitespace-nowrap px-3 py-3 text-center font-medium">복습 필요도</th>
              <th className="px-3 py-3 text-right font-medium">
                피드백
                <div className="font-mono text-[10px] text-slate-400">count</div>
              </th>
              <th className="px-3 py-3 text-right font-medium">
                고유 제출
                <div className="font-mono text-[10px] text-slate-400">distinct_submission_count</div>
              </th>
              <th className="px-3 py-3 text-right font-medium">
                대화
                <div className="font-mono text-[10px] text-slate-400">chats</div>
              </th>
              <th className="px-5 py-3 text-center font-medium">
                반복 여부
                <div className="font-mono text-[10px] text-slate-400">is_recurring</div>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => {
              const meta = KINDS.find((k) => k.key === r.kind)!;
              return (
                <tr key={`${r.kind}:${r.issue_id}`} className="hover:bg-slate-50/70">
                  <td className="px-5 py-4">
                    <Badge tone={meta.tone}>{meta.label}</Badge>
                  </td>
                  <td className="px-5 py-4">
                    <div className="font-medium text-slate-900">{r.title}</div>
                    <div className="mt-0.5 font-mono text-[11px] text-slate-400">{r.issue_id}</div>
                    {r.notes ? <div className="mt-1 text-xs text-slate-500">{r.notes}</div> : null}
                    {r.chats.map((c) => (
                      <div key={c.chat_id} className="mt-1 break-words text-xs text-slate-500">
                        {SIGNALS[c.signal]} · “{c.quote}”
                      </div>
                    ))}
                  </td>
                  <td className="px-3 py-4">
                    <div role="group" aria-label={`${r.title} 복습 필요도`} className="mx-auto flex w-fit rounded-full bg-slate-100 p-0.5">
                      {PRIORITIES.map((p) => (
                        <button
                          key={p.key}
                          type="button"
                          title={p.hint}
                          aria-pressed={r.priority === p.key}
                          disabled={saving !== null}
                          onClick={() => void rate(r, p.key)}
                          className={`h-8 w-9 rounded-full text-sm transition ${
                            r.priority === p.key ? 'bg-white font-semibold text-blue-700 shadow-sm' : 'text-slate-500 hover:text-slate-900'
                          }`}
                        >
                          {p.label}
                        </button>
                      ))}
                    </div>
                  </td>
                  <td className="px-3 py-4 text-right tabular-nums">{r.count}</td>
                  <td className="px-3 py-4 text-right tabular-nums">{r.distinct_submission_count}</td>
                  <td className="px-3 py-4 text-right tabular-nums">{r.chats.length}</td>
                  <td className="px-5 py-4 text-center">
                    {r.is_recurring ? <Badge tone="emerald">true</Badge> : <Badge>false</Badge>}
                  </td>
                </tr>
              );
            })}
            {!loading && !error && rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-5 py-12 text-center text-slate-500">
                  {status === 'open' ? '미해결' : '해결된'} 항목이 없습니다.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-slate-400">
        {countOf('misconceptions') + countOf('recurring_mistakes') + countOf('unknowns')}개 항목 · count는 피드백 개수,
        distinct_submission_count는 고유 제출 수, chats는 약점이 드러난 대화 수입니다.
      </p>
    </div>
  );
}

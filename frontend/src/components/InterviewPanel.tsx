import { ChatMessage } from './Markdown';
import { useEffect, useRef } from 'react';
import { absoluteUrl, getInterviews, summaryLabels, type Interview } from '../api';
import { useResource } from '../lib/useResource';
import type { SourceFile } from './SourcesDialog';
import { ErrorNotice } from './ui';

interface Props {
  course: string;
  session: Interview | null;
  files: SourceFile[];
  selected: SourceFile[];
  busy: boolean;
  pending: string;
  canStart: boolean;
  onStart: () => void;
  onOpen: (id: string | null) => void;
}

export const chip = 'rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-700 hover:border-blue-300 hover:bg-blue-50 disabled:opacity-50';

export function InterviewPanel({course, session, files, selected, busy, pending, canStart, onStart, onOpen}: Props) {
  const active = useResource(session ? null : course, () => getInterviews(course), busy);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (session || busy) bottom.current?.scrollIntoView({block: 'nearest'});
  }, [session, busy]);
  const ids = session?.lecture_ids ?? selected.map(f => f.id);
  const summary = session?.summary;
  return (
    <div className="space-y-5 break-words">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Interview <span className="text-sm font-normal text-slate-500">· 1:1 과외</span></h2>
        {session && <button className={chip} disabled={busy} onClick={() => onOpen(null)}>
          {summary ? '새 인터뷰' : '저장하고 나가기'}
        </button>}
      </div>
      <div className="rounded-2xl bg-slate-50 px-5 py-4 text-sm leading-6 text-slate-600">
        <p className="font-medium text-slate-900">{session?.state.scope ?? (ids.length ? '선택한 강의 전체' : '위의 자료 추가 버튼을 눌러 강의를 1~10개 선택해 줘.')}</p>
        {ids.map(id => {
          const file = files.find(f => f.id === id);
          return <div key={id}>{file?.download_url ?
            <a className="text-blue-700 hover:underline" href={absoluteUrl(file.download_url)} target="_blank" rel="noreferrer">{file.name} ↗</a>
            : file?.name ?? id}</div>;
        })}
        {session && <p className="mt-1 text-xs">이 대화는 시작할 때 고른 자료로 이어져. 파일을 바꾸려면 새로 시작해 줘.</p>}
      </div>
      {!session && <>
        <p className="text-sm leading-6">무엇부터 물어볼지 몰라도 괜찮아. 자료를 읽고 내가 먼저 질문할게.<br/>집중할 쪽이나 제외할 범위가 있으면 아래에 적어 줘.</p>
        <button disabled={!canStart || busy} onClick={onStart} className="rounded-full bg-blue-700 px-5 py-2.5 text-sm font-medium text-white disabled:bg-slate-300">과외 시작</button>
        {active.error && <ErrorNotice info={active.error}/>}
        {!!active.data?.length && <section className="space-y-2">
          <h3 className="pt-3 font-semibold">이어 하기</h3>
          {active.data.map(s => <button key={s.id} disabled={busy} onClick={() => onOpen(s.id)}
            className="block w-full rounded-2xl border border-slate-200 p-4 text-left hover:bg-blue-50">
            <span className="block truncate text-xs text-slate-500">{new Date(s.updated_at).toLocaleString('ko-KR')} · {s.scope} · {s.lecture_ids.map(id => files.find(f => f.id === id)?.name ?? id).join(', ')}</span>
            <span className="mt-1 block truncate text-sm">{s.last_question}</span>
          </button>)}
        </section>}
      </>}
      <div role="log" aria-label="과외 대화" className="space-y-5">
        {session?.turns.map((t, n) => !t.text ? null : t.role === 'student' ?
          <p key={n} className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-2xl bg-blue-50 px-4 py-3">{t.text}</p> :
          <div key={n} className="flex gap-3">
            <img src={import.meta.env.VITE_AVATAR} alt="" className="h-9 w-9 rounded-full object-cover"/>
            <div className="min-w-0">
              <div className="mb-1 text-xs text-slate-500">{t.answered_by?.label ?? '선생님'}
                {t.evidence && <> · {files.find(f => f.id === t.evidence?.lecture_id)?.name} {t.evidence.locator}</>}
              </div>
              <ChatMessage source={t.text} />
            </div>
          </div>)}
        {busy && <div className="space-y-2">{pending && <p className="ml-auto w-fit rounded-2xl bg-blue-50 px-4 py-3">{pending}</p>}
          <p role="status" className="text-sm text-slate-500">자료와 대화를 확인하고 있어…</p></div>}
      </div>
      {summary && <section className="space-y-4 rounded-3xl border border-slate-200 p-5">
        <h3 className="text-lg font-semibold">오늘의 인터뷰</h3>
        {Object.entries(summaryLabels).map(([key, label]) => <div key={key}>
          <h4 className="font-medium">{label}</h4>
          <p className="whitespace-pre-line text-sm leading-6 text-slate-600">{summary[key as keyof typeof summary].join('\n') || '없음'}</p>
        </div>)}
        <div className="rounded-xl bg-blue-50 p-4"><h4 className="mb-1 text-sm font-semibold text-blue-800">다음에 바로 물어볼 한 문제</h4>{session.next_question}</div>
      </section>}
      <div ref={bottom}/>
    </div>
  );
}

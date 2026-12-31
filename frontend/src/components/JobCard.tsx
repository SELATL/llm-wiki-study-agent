import { ChatMessage, Markdown } from './Markdown';
import { useMemo, useState } from 'react';
import { downloadPdf, type Job, type Skill, type Turn } from '../api';
import { formatDateTime, formatTime, fullTitle, type Round } from '../lib/derive';
import { jobErrorInfo, toErrorInfo, type ErrorInfo } from '../lib/errors';
import { parseExam, parseFeedback } from '../lib/feedback';
import { useText } from '../lib/useResource';
import { GradeReport } from './GradeReport';
import { ErrorNotice, GradingBadge, Spinner } from './ui';

export const SKILLS: Record<Skill, { label: string; working: string; icon: string }> = {
  examiner: { label: '시험 출제', working: '시험지를 출제하는 중…', icon: '📝' },
  grader: { label: '채점', working: '답안을 채점하는 중…', icon: '✅' },
  tutor: { label: 'Standard mode', working: '답변을 작성하는 중…', icon: '💬' },
  notes: { label: '자료 만들기', working: '요점 정리 노트를 만드는 중…', icon: '🗒️' },
  wiki_curator: { label: '위키 갱신', working: '위키를 갱신하는 중…', icon: '📚' },
};

function when(iso: string): string {
  return new Date(iso).toDateString() === new Date().toDateString() ? formatTime(iso) : formatDateTime(iso);
}

export function JobCard({
  turn: { job, exam_id: examId, prompt },
  rounds,
  onOpenExams,
}: {
  turn: Turn;
  rounds: Round[];
  onOpenExams: () => void;
}) {
  const skill = SKILLS[job.skill];
  const active = job.status === 'queued' || job.status === 'running';
  const answeredBy = job.result?.answered_by;
  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
      <header className="flex items-center gap-3">
        <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-full bg-[#f0f4f9] text-sm">
          {skill.icon}
        </span>
        <h3 className="text-sm font-semibold text-slate-900">{skill.label}</h3>
        <time dateTime={job.created_at} className="text-xs text-slate-400">
          {when(job.created_at)}
        </time>
        {answeredBy ? (
          <span className="min-w-0 truncate text-xs text-slate-400">
            {answeredBy.label}
            {answeredBy.fallback_from ? (
              <span title="기본 모델을 쓸 수 없어(크레딧/할당량 부족) 대체 모델이 답했습니다"> (대체 모델)</span>
            ) : null}
          </span>
        ) : null}
        {active ? (
          <span className="ml-auto flex items-center gap-2 text-xs text-blue-700">
            <Spinner className="h-3.5 w-3.5 border-blue-200 border-t-blue-600" />
            {job.status === 'queued' ? '대기 중' : '진행 중'}
          </span>
        ) : null}
      </header>

      {prompt ? (
        <p className="mt-3 whitespace-pre-wrap rounded-xl bg-[#f0f4f9] px-3 py-2 text-sm leading-6 text-slate-700">
          {prompt}
        </p>
      ) : null}

      <div className="mt-3 text-sm">
        {active ? <p className="text-slate-500">{skill.working}</p> : null}
        {job.status === 'failed' || job.status === 'timed_out' ? (
          <ErrorNotice
            info={
              job.error
                ? jobErrorInfo(job.error)
                : { status: null, code: job.status, message: '작업이 완료되지 않았습니다.' }
            }
          />
        ) : null}
        {job.status === 'succeeded' ? (
          <Result job={job} examId={examId} rounds={rounds} onOpenExams={onOpenExams} />
        ) : null}
      </div>
    </article>
  );
}

function Result({
  job,
  examId,
  rounds,
  onOpenExams,
}: {
  job: Job;
  examId: string | null;
  rounds: Round[];
  onOpenExams: () => void;
}) {
  const artifacts = job.result?.artifacts ?? [];

  if (job.skill === 'examiner') {
    const examArtifact = artifacts.find((a) => a.kind === 'exam');
    const round = rounds.find((r) => r.exam.id === examArtifact?.id);
    return (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-slate-700">
          {round ? (
            <>
              <span className="font-semibold text-slate-900">{fullTitle(round)}</span>가 준비됐어요 ·{' '}
              {round.exam.question_count}문항 · {round.exam.total_possible}점 만점
            </>
          ) : (
            '새 시험지가 준비됐어요.'
          )}
        </p>
        <button
          type="button"
          onClick={onOpenExams}
          className="rounded-full bg-[#d3e3fd] px-4 py-1.5 text-xs font-medium text-slate-900 transition hover:bg-[#c2d7fb]"
        >
          시험지 &amp; 분석에서 보기
        </button>
      </div>
    );
  }

  if (job.skill === 'grader') {
    const fb = artifacts.find((a) => a.kind === 'feedback');
    const round = rounds.find((r) => r.exam.id === examId);
    const listed = round?.exam.feedbacks.find((f) => f.id === fb?.id);
    return (
      <div>
        <div className="flex flex-wrap items-center gap-2 text-slate-700">
          <span className="font-semibold text-slate-900">{round ? fullTitle(round) : '시험지'}</span> 채점을
          마쳤어요.
          <GradingBadge status={job.result?.grading_status ?? null} />
          {listed ? (
            <span className="ml-auto font-semibold tabular-nums text-slate-900">
              {listed.total_awarded ?? '판독 불가'} / {listed.total_possible}점
            </span>
          ) : null}
        </div>
        {fb?.download_url ? (
          <GradeDetail feedbackUrl={fb.download_url} examUrl={round?.exam.download_url ?? null} />
        ) : null}
      </div>
    );
  }

  if (job.skill === 'notes') {
    const note = artifacts.find((a) => a.kind === 'note');
    if (note?.download_url) return <NotesResult url={note.download_url} course={job.course} />;
  }

  if (job.skill === 'tutor' && job.result?.answer) {
    // Only validated course asset URLs can become inline images.
    return <ChatMessage source={job.result.answer} />;
  }

  return <p className="text-slate-500">완료했어요.</p>;
}

/** Fetches the feedback (and its exam, for question text) only once the user opens it. */
function GradeDetail({ feedbackUrl, examUrl }: { feedbackUrl: string; examUrl: string | null }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="text-xs font-medium text-blue-700 hover:underline"
      >
        {open ? '채점 결과 접기' : '채점 결과 자세히 보기'}
      </button>
      {open ? <GradeBody feedbackUrl={feedbackUrl} examUrl={examUrl} /> : null}
    </div>
  );
}

function GradeBody({ feedbackUrl, examUrl }: { feedbackUrl: string; examUrl: string | null }) {
  const fbDoc = useText(feedbackUrl);
  const examDoc = useText(examUrl);
  const feedback = useMemo(() => (fbDoc.data === null ? null : parseFeedback(fbDoc.data)), [fbDoc.data]);
  const exam = useMemo(() => (examDoc.data === null ? null : parseExam(examDoc.data)), [examDoc.data]);
  return (
    <div className="mt-3">
      {fbDoc.loading ? <Spinner /> : null}
      {fbDoc.error ? <ErrorNotice info={fbDoc.error} /> : null}
      {fbDoc.data !== null && !feedback ? (
        <ErrorNotice info={{ status: null, code: 'feedback_unreadable', message: '피드백 문서를 해석할 수 없습니다.' }} />
      ) : null}
      {feedback ? <GradeReport feedback={feedback} exam={exam} /> : null}
    </div>
  );
}

/** The saved study note, shown inline, with a PDF export of the same file. */
function NotesResult({ url, course }: { url: string; course: string }) {
  const doc = useText(url);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const title = doc.data?.match(/^title: ['"]?(.+?)['"]?$/m)?.[1] ?? '학습 자료';

  async function exportPdf() {
    setBusy(true);
    setError(null);
    try {
      await downloadPdf(url, `${title.replace(/[\\/:*?"<>|]/g, ' ').trim()}.pdf`);
    } catch (e) {
      setError(toErrorInfo(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-slate-700">
          <span className="font-semibold text-slate-900">{title}</span> 정리를 볼트에 저장했어요.
        </p>
        <button
          type="button"
          onClick={() => void exportPdf()}
          disabled={busy}
          className="rounded-full bg-[#d3e3fd] px-4 py-1.5 text-xs font-medium text-slate-900 transition hover:bg-[#c2d7fb] disabled:opacity-50"
        >
          {busy ? 'PDF 만드는 중…' : 'PDF 내보내기'}
        </button>
      </div>
      {error ? <ErrorNotice info={error} className="mt-2" /> : null}
      <div className="mt-3 max-h-[32rem] overflow-y-auto rounded-xl border border-slate-200 px-4 py-3">
        {doc.loading ? <Spinner /> : null}
        {doc.error ? <ErrorNotice info={doc.error} /> : null}
        {doc.data !== null ? <Markdown source={doc.data} course={course} /> : null}
      </div>
    </div>
  );
}

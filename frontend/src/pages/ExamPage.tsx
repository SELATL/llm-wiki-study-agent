import { useMemo, useState } from 'react';
import { downloadPdf, getExams, getWiki, TERMINAL_STATUSES, type WikiSnapshot } from '../api';
import { Badge, ErrorNotice, Spinner, type Tone } from '../components/ui';
import { Markdown } from '../components/Markdown';
import { GradeReport } from '../components/GradeReport';
import { ShareButton } from '../components/ShareButton';
import { WeaknessPanel } from '../components/WeaknessPanel';
import {
  formatDateTime,
  formatTime,
  fullTitle,
  liveRounds,
  ROUND_STATUS,
  roundLabel,
  roundStatus,
  type Round,
  type Tracked,
} from '../lib/derive';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';
import { parseExam, parseFeedback } from '../lib/feedback';
import { useResource, useText, type Resource } from '../lib/useResource';
import type { UploadIntent } from './UploadPage';

const PRIMARY =
  'rounded-full bg-blue-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-blue-700';

interface Props {
  course: string;
  courseTitle: string;
  tracked: Tracked[];
  onUpload: (intent?: UploadIntent) => void;
  onWiki: () => void;
  /** The exam to show first; the newest one otherwise. */
  openId: string | null;
  /** Changes when a recall exam was made, so the list is read again. */
  recallVersion: string;
}

export function ExamPage({ course, courseTitle, tracked, onUpload, onWiki, openId, recallVersion }: Props) {
  const running = (t: Tracked) => !TERMINAL_STATUSES.includes(t.job.status);
  // Finishing an examiner or grader job changes the exam list and the wiki, so it refetches both.
  const finished = tracked
    .filter((t) => (t.job.skill === 'examiner' || t.job.skill === 'grader') && t.job.status === 'succeeded')
    .map((t) => t.job.job_id)
    .join(',');
  const exams = useResource(course, () => getExams(course), `${finished}|${recallVersion}`);
  const wiki = useResource(course, () => getWiki(course), finished);

  const rounds = useMemo(() => liveRounds(exams.data ?? []), [exams.data]);
  const drafting = tracked.filter((t) => t.job.skill === 'examiner' && running(t)).length;
  const grading = new Set(tracked.flatMap((t) => (t.job.skill === 'grader' && running(t) && t.examId ? [t.examId] : [])));

  const [pickedId, setPickedId] = useState<string | null>(openId);
  const round = rounds.find((r) => r.exam.id === pickedId) ?? rounds.at(-1) ?? null;

  const empty = exams.data !== null && rounds.length === 0 && drafting === 0;

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900">시험지 &amp; 분석</h1>
          <p className="mt-2 text-sm text-slate-500">
            {rounds.length
              ? `시험지 ${rounds.length}개 · 하나를 고르면 시험지, 채점 결과, 약점 분석을 함께 볼 수 있어요.`
              : '출제한 시험지와 플래너의 액티브 리콜 시험지가 쌓입니다.'}
          </p>
        </div>
        {exams.loading ? <Spinner /> : null}
      </div>

      {exams.error ? <ErrorNotice info={exams.error} className="mt-6" /> : null}

      {empty ? (
        <div className="mt-10 rounded-3xl border border-dashed border-slate-300 px-6 py-16 text-center">
          <div className="font-medium text-slate-800">아직 출제된 시험지가 없습니다.</div>
          <p className="mt-2 text-sm text-slate-500">강의 자료를 올리고 시험 출제를 요청하면 1회차 시험지가 생깁니다.</p>
          <button type="button" onClick={() => onUpload()} className={`mt-6 ${PRIMARY}`}>
            자료 업로드로 이동
          </button>
        </div>
      ) : null}

      {rounds.length || drafting ? (
        <div className="mt-8 grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
          <nav aria-label="시험지 목록" className="lg:sticky lg:top-0 lg:self-start">
            <ol className="flex gap-2 overflow-x-auto pb-1 lg:max-h-[calc(100vh-12rem)] lg:flex-col lg:overflow-y-auto">
              {rounds.map((r) => (
                <li key={r.exam.id} className="shrink-0">
                  <RoundItem
                    round={r}
                    grading={grading.has(r.exam.id)}
                    selected={r === round}
                    onSelect={() => setPickedId(r.exam.id)}
                  />
                </li>
              ))}
              {Array.from({ length: drafting }, (_, i) => (
                <li
                  key={`drafting-${i}`}
                  className="shrink-0 rounded-2xl border border-dashed border-slate-300 px-4 py-3 text-sm text-slate-500"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{roundLabel(rounds.filter((r) => !r.exam.recall).length + i + 1)}</span>
                    <Spinner />
                  </div>
                  <div className="mt-1 text-xs">출제 중…</div>
                </li>
              ))}
            </ol>
          </nav>

          {round ? (
            <RoundDetail
              key={round.exam.id}
              round={round}
              course={course}
              courseTitle={courseTitle}
              grading={grading.has(round.exam.id)}
              wiki={wiki}
              onSubmit={() => onUpload({ examId: round.exam.id, label: fullTitle(round) })}
              onWiki={onWiki}
            />
          ) : (
            <div className="flex items-center gap-3 rounded-3xl border border-slate-200 px-6 py-10 text-sm text-slate-600">
              <Spinner /> 시험지를 출제하는 중입니다. 끝나면 자동으로 표시됩니다.
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

function RoundItem({
  round,
  grading,
  selected,
  onSelect,
}: {
  round: Round;
  grading: boolean;
  selected: boolean;
  onSelect: () => void;
}) {
  const status: { label: string; tone: Tone } = grading
    ? { label: '채점 중', tone: 'blue' }
    : ROUND_STATUS[roundStatus(round.exam)];
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected ? 'true' : undefined}
      title={round.exam.id}
      className={`w-full min-w-[12rem] rounded-2xl px-4 py-3 text-left transition ${
        selected ? 'bg-[#d3e3fd] shadow-sm' : 'bg-slate-50 hover:bg-slate-100'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className={`text-sm text-slate-900 ${selected ? 'font-semibold' : 'font-medium'}`}>
          {round.title}
        </span>
        <Badge tone={status.tone}>{status.label}</Badge>
      </div>
      <div className="mt-1 text-xs text-slate-500">
        {round.exam.recall ? `${round.exam.recall.week}주차 · ` : ''}
        {formatDateTime(round.exam.created_at)} · {round.exam.question_count}문항
      </div>
    </button>
  );
}

function RoundDetail({
  round,
  course,
  courseTitle,
  grading,
  wiki,
  onSubmit,
  onWiki,
}: {
  round: Round;
  course: string;
  courseTitle: string;
  grading: boolean;
  wiki: Resource<WikiSnapshot>;
  onSubmit: () => void;
  onWiki: () => void;
}) {
  const { title, exam } = round;
  const examDoc = useText(exam.download_url);
  const parsedExam = useMemo(() => (examDoc.data === null ? null : parseExam(examDoc.data)), [examDoc.data]);

  // Feedbacks are oldest first, so the latest submission is the default.
  const [feedbackId, setFeedbackId] = useState<string | null>(null);
  const chosen = exam.feedbacks.find((f) => f.id === feedbackId) ?? exam.feedbacks.at(-1) ?? null;
  const fbDoc = useText(chosen?.download_url ?? null);
  const feedback = useMemo(() => (fbDoc.data === null ? null : parseFeedback(fbDoc.data)), [fbDoc.data]);

  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState<ErrorInfo | null>(null);

  async function exportPdf() {
    setPdfBusy(true);
    setPdfError(null);
    try {
      await downloadPdf(exam.download_url, `${courseTitle}_${fullTitle(round).replace(/[<>]/g, '').replaceAll(' ', '_')}.pdf`);
    } catch (e) {
      setPdfError(toErrorInfo(e));
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className="min-w-0 space-y-6">
      <header>
        <h2 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h2>
        <p className="mt-1 text-sm text-slate-500">
          {exam.recall ? `${exam.recall.week}주차 복습 · ` : ''}
          {formatDateTime(exam.created_at)} · {exam.question_count}문항 · {exam.total_possible}점 만점
        </p>
        <p className="mt-0.5 font-mono text-[10px] text-slate-400">{exam.id}</p>
      </header>

      <section aria-labelledby="preview-heading" className="rounded-3xl border border-slate-200">
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-6 py-3">
          <h3 id="preview-heading" className="font-semibold text-slate-900">
            시험지 미리보기
          </h3>
          <ShareButton label="PDF 내보내기" busy={pdfBusy} onClick={() => void exportPdf()} />
        </header>
        {pdfError ? <ErrorNotice info={pdfError} className="mx-6 mt-4" /> : null}
        <div className="max-h-[28rem] overflow-y-auto px-6 py-6">
          {examDoc.loading ? <Spinner /> : null}
          {examDoc.error ? <ErrorNotice info={examDoc.error} /> : null}
          {examDoc.data !== null ? <Markdown source={examDoc.data} course={course} /> : null}
        </div>
      </section>

      <section aria-labelledby="grade-heading" className="rounded-3xl bg-[#f0f4f9] p-5">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <h3 id="grade-heading" className="font-semibold text-slate-900">
            채점 결과
          </h3>
          {exam.feedbacks.length > 1 ? (
            <select
              aria-label="제출 선택"
              value={chosen?.id ?? ''}
              onChange={(e) => setFeedbackId(e.target.value)}
              className="rounded-lg bg-white px-2 py-1 text-xs ring-1 ring-slate-200"
            >
              {exam.feedbacks.map((f, i) => (
                <option key={f.id} value={f.id}>
                  제출 {i + 1} · {formatTime(f.created_at)} ·{' '}
                  {f.total_awarded === null ? '검토 필요' : `${f.total_awarded}/${f.total_possible}`}
                </option>
              ))}
            </select>
          ) : null}
        </header>

        <div className="mt-4 space-y-4">
          {grading ? (
            <div className="flex items-center gap-2 text-sm text-slate-600">
              <Spinner /> 새 답안을 채점하는 중입니다. 끝나면 자동으로 표시됩니다.
            </div>
          ) : null}
          {!chosen && !grading ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-8 text-center">
              <div className="font-medium text-slate-800">아직 채점된 답안이 없습니다.</div>
              <p className="mt-1 text-sm text-slate-500">답안 파일을 올리고 이 시험지로 채점을 요청해 보세요.</p>
              <button type="button" onClick={onSubmit} className={`mt-5 ${PRIMARY}`}>
                답안 제출하러 가기
              </button>
            </div>
          ) : null}
          {fbDoc.loading ? <Spinner /> : null}
          {fbDoc.error ? <ErrorNotice info={fbDoc.error} /> : null}
          {fbDoc.data !== null && !feedback ? (
            <ErrorNotice
              info={{ status: null, code: 'feedback_unreadable', message: '피드백 문서를 해석할 수 없습니다.' }}
            />
          ) : null}
          {feedback ? <GradeReport feedback={feedback} exam={parsedExam} /> : null}
        </div>
      </section>

      {fbDoc.loading ? null : <WeaknessPanel feedback={feedback} wiki={wiki} onOpenWiki={onWiki} />}
    </div>
  );
}

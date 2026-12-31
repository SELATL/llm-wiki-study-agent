import { getInterview, interviewActions, sendInterview, type Interview, type InterviewAction } from '../api';
import { InterviewPanel, chip } from '../components/InterviewPanel';
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import {
  ACCEPT,
  createJob,
  deleteChat,
  getChat,
  getChats,
  getExams,
  getModels,
  getSources,
  RECORD_TYPE,
  TERMINAL_STATUSES,
  uploadFile,
  type Chat,
  type JobRequest,
  type ModelCatalog,
} from '../api';
import { ChatList, chatTitle } from '../components/ChatList';
import { JobCard } from '../components/JobCard';
import { nameSources, SourcesDialog, type SourceFile, type UploadKind, type UploadProgress } from '../components/SourcesDialog';
import { ErrorNotice, Spinner } from '../components/ui';
import { fullTitle, liveRounds, type Round, type Tracked } from '../lib/derive';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';
import { useResource } from '../lib/useResource';

/** Each mode is named after the skill it runs, which also keys its default model in GET /api/models. */
type Mode = 'tutor' | 'interviewer' | 'examiner' | 'grader' | 'notes';

/** In menu order. A mode without a blurb shows its label alone. */
const MODES: Record<Mode, { label: string; blurb?: string; placeholder: string }> = {
  tutor: {
    label: 'Standard mode',
    placeholder: '선택한 자료를 바탕으로 질문해 보세요',
  },
  interviewer: {
    label: '약점 분석',
    blurb: 'AI가 나를 이해하고 약점을 찾아줘요',
    placeholder: '범위를 적거나 바로 시작해 보세요',
  },
  examiner: {
    label: '시험 출제',
    placeholder: '추가 요청이 있으면 입력하거나, 바로 ↑ 버튼을 눌러 출제하세요',
  },
  grader: {
    label: '채점',
    placeholder: '채점 시 참고할 요청이 있으면 입력하세요 (선택)',
  },
  notes: {
    label: '자료 만들기',
    placeholder: '어떤 내용을 정리할지 적어 주세요 (예: 3주차 수치미분 공식이랑 오차 비교 위주로 요점 정리해 줘)',
  },
};
const MODE_KEYS = Object.keys(MODES) as Mode[];

const MAX_PROMPT = 2000;
const MAX_SOURCES = 10;
const POLL_MS = 900;

/** Opens the page ready to grade an answer sheet against one exam. */
export interface UploadIntent {
  examId: string;
  label: string;
}

/** A sendable request with a one-line summary, or the reason it can't be sent yet. */
type Draft = { req: JobRequest; note: string } | { req: null; note: string };

interface Props {
  course: string;
  intent?: UploadIntent;
  /** File names this browser kept from uploads made before the server stored them, by file id. */
  rememberedNames: Readonly<Record<string, string>>;
  tracked: Tracked[];
  onTrack: (t: Tracked) => void;
  /** The open chat; null starts a new one with the next request. */
  chatId: string | null;
  onChat: (id: string | null) => void;
  onOpenExams: () => void;
}

export function UploadPage({ course, intent, rememberedNames, tracked, onTrack, chatId, onChat, onOpenExams }: Props) {
  const [tab, setTab] = useState<UploadKind>('lecture');
  const [checked, setChecked] = useState<ReadonlySet<string>>(new Set());
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [uploadError, setUploadError] = useState<ErrorInfo | null>(null);
  // Bumped after each upload so the vault file list refetches.
  const [uploaded, setUploaded] = useState(0);
  const picker = useRef<HTMLInputElement>(null);
  const [addingSources, setAddingSources] = useState(false);

  const [mode, setMode] = useState<Mode>('tutor');
  const [text, setText] = useState('');
  const [examId, setExamId] = useState<string | null>(null);
  const [submissionId, setSubmissionId] = useState<string | null>(null);
  // A model override applies only to the mode it was picked in, so changing mode shows 자동 again.
  const [modelPick, setModelPick] = useState<{ mode: Mode; id: string } | null>(null);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<ErrorInfo | null>(null);

  // Bumped to refetch the open chat, and the list after a chat is deleted.
  const [changes, setChanges] = useState(0);
  const [listChanges, setListChanges] = useState(0);
  const chat = useResource(chatId, () => getChat(course, chatId!), changes);
  const turns = chat.data?.turns ?? [];
  const chatStatuses = [...turns, ...tracked].map((t) => t.job.job_id + t.job.status).join(',');
  const chats = useResource(course, () => getChats(course), `${listChanges} ${chatStatuses}`);
  const waiting = turns.filter((t) => !TERMINAL_STATUSES.includes(t.job.status)).length;

  // The server holds the chat, so an unfinished request is followed there, also when another browser sent it.
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setTimeout(() => setChanges((n) => n + 1), POLL_MS);
    return () => window.clearTimeout(timer);
  }, [chat.data, chat.error]);

  // A chat deleted elsewhere leaves a new one open.
  useEffect(() => {
    if (chat.error?.code === 'chat_not_found') onChat(null);
  }, [chat.error]);

  // Opening a chat selects the sources its last request used. A chat just started keeps the current selection.
  const [restoring, setRestoring] = useState(chatId);
  useEffect(() => {
    if (!chat.data || chat.data.id !== restoring) return;
    setRestoring(null);
    setChecked(new Set(chat.data.turns.filter((t) => t.job.skill !== 'grader').at(-1)?.source_ids));
  }, [chat.data, restoring]);

  const lastTurn = useRef<HTMLLIElement>(null);
  useEffect(() => {
    lastTurn.current?.scrollIntoView({ block: 'start' });
  }, [chat.data?.id, turns.length]);

  function openChat(id: string | null) {
    if (interviewing) chooseMode('tutor');
    setSendError(null);
    if (id === chatId && !interviewing) return;
    setRestoring(id);
    setChecked(new Set());
    onChat(id);
  }

  async function removeChat(target: Chat) {
    if (!window.confirm(`'${chatTitle(target)}' 대화를 삭제할까요?\n옵시디언의 이 대화 정리와, 여기서 배운 프로필과 약점 기록도 함께 지워집니다. 직접 고친 내용과 만든 시험지, 자료 파일은 남습니다.`)) return;
    setSendError(null);
    try {
      await deleteChat(course, target.id);
      if (target.id === chatId) openChat(null);
    } catch (e) {
      setSendError(toErrorInfo(e));
    }
    setListChanges((n) => n + 1);
  }

  // An intent from '답안 제출하러 가기' sets up grading, also when this page is already open.
  const [appliedIntent, setAppliedIntent] = useState<UploadIntent | undefined>();
  if (intent && intent !== appliedIntent) {
    setAppliedIntent(intent);
    setMode('grader');
    setExamId(intent.examId);
    setTab('submission');
  }

  // The vault decides which files exist; jobs only accept files of the dashboard's record type.
  const sources = useResource(course, () => getSources(course), uploaded);
  const byKind = useMemo(() => {
    const live = (sources.data ?? []).filter((s) => s.record_type === RECORD_TYPE);
    const files = nameSources(live, rememberedNames).reverse();
    return {
      lecture: files.filter((f) => f.kind === 'lecture'),
      submission: files.filter((f) => f.kind === 'submission'),
    };
  }, [sources.data, rememberedNames]);
  const checkedLectures = byKind.lecture.filter((u) => checked.has(u.id));
  const checkedSubmissions = byKind.submission.filter((u) => checked.has(u.id));

  // Finished examiner and grader jobs change the exam list, so they refetch it.
  const finished = tracked
    .filter((t) => (t.job.skill === 'examiner' || t.job.skill === 'grader') && t.job.status === 'succeeded')
    .map((t) => t.job.job_id)
    .join(',');
  const exams = useResource(course, () => getExams(course), finished);
  const models = useResource('models', getModels);
  const catalog = models.data?.choices.length ? models.data : null;
  const model = modelPick?.mode === mode && catalog?.choices.some((c) => c.id === modelPick.id) ? modelPick.id : null;
  const rounds = useMemo(() => liveRounds(exams.data ?? []), [exams.data]);
  const round = rounds.find((r) => r.exam.id === examId) ?? rounds.at(-1) ?? null;
  const submission =
    byKind.submission.find((u) => u.id === submissionId) ??
    (checkedSubmissions.length === 1 ? checkedSubmissions[0] : null);

  // Uploads are one file per request, so a multi-file add uploads sequentially.
  async function addFiles(files: File[], kind: UploadKind, forGrading = false) {
    if (files.length === 0 || progress) return;
    setUploadError(null);
    setTab(kind);
    try {
      for (const [index, file] of files.entries()) {
        setProgress({ index, total: files.length, name: file.name });
        const upload = await uploadFile(file, { course, kind });
        setUploaded((n) => n + 1);
        setChecked((cur) => new Set(cur).add(upload.id));
        if (forGrading) setSubmissionId(upload.id);
      }
    } catch (e) {
      setUploadError(toErrorInfo(e));
    } finally {
      setProgress(null);
    }
  }

  function check(ids: string[], on: boolean) {
    setChecked((cur) => {
      const next = new Set(cur);
      for (const id of ids) {
        if (on) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  }

  const [session, setSession] = useState<Interview | null>(null);
  const [pending, setPending] = useState('');
  const [answer, setAnswer] = useState('');
  const interviewing = mode === 'interviewer';
  const possible = session ? session.status === 'active' && !!answer.trim()
    : checkedLectures.length > 0 && checkedLectures.length <= MAX_SOURCES;
  const canInterview = possible && answer.length <= MAX_PROMPT;

  function chooseMode(next: Mode) {
    if (next === 'interviewer') {
      setTab('lecture');
      if (!interviewing) setModelPick(null);
    }
    setSendError(null);
    setMode(next);
  }

  async function interview(action: InterviewAction = 'answer', open?: string | null) {
    if (sending || (open === undefined && action === 'answer' && !canInterview)) return;
    setSendError(null);
    setSending(true);
    const msg = action === 'answer' ? answer.trim() : '';
    if (session && open === undefined && action === 'answer' &&
        /^(잠깐|잠시|일단)?(멈춰|중단|쉬자|중단하자|멈추자|나중에하자|저장하고나가기)[.!~]*$/.test(msg.replace(/\s/g, ''))) {
      open = null;
    }
    setPending(open !== undefined ? '' : action === 'answer' ? msg : interviewActions[action]);
    try {
      const next = open === undefined
        ? await sendInterview(course, session, checkedLectures.map(f => f.id), action, msg, model)
        : open ? await getInterview(course, open) : null;
      setSession(next);
      if (open && next) {
        setTab('lecture');
        setChecked(cur => new Set([...byKind.submission.filter(f => cur.has(f.id)).map(f => f.id), ...next.lecture_ids]));
      }
      if (action === 'answer' || next?.status === 'ended') setAnswer('');
    } catch (e) {
      setSendError(toErrorInfo(e));
    } finally {
      setPending('');
      setSending(false);
    }
  }

  const draft = buildDraft();
  const enabled = interviewing ? canInterview : !!draft.req;
  function buildDraft(): Draft {
    if (interviewing) return {req: null, note: answer.length > MAX_PROMPT ? '2,000자 이내로 입력하세요' :
      session ? session.status === 'ended' ? '종료됨' : '1:1 과외' : possible ? '과외 시작' : '강의 1~10개 선택'};
    const prompt = text.trim();
    if (prompt.length > MAX_PROMPT) return { req: null, note: `요청은 ${MAX_PROMPT}자 이하로 입력해 주세요.` };
    const extra = { ...(prompt ? { prompt } : {}), ...(model ? { model } : {}) };

    if (mode === 'examiner') {
      const n = checkedLectures.length;
      if (n < 1 || n > MAX_SOURCES) return { req: null, note: `자료 추가에서 강의를 1–${MAX_SOURCES}개 선택하세요` };
      return {
        req: { skill: 'examiner', course, lecture_ids: checkedLectures.map((u) => u.id), ...extra },
        note: `강의 ${n}개로 출제`,
      };
    }
    if (mode === 'notes') {
      const n = checkedLectures.length;
      if (n < 1 || n > MAX_SOURCES) return { req: null, note: `자료 추가에서 강의를 1–${MAX_SOURCES}개 선택하세요` };
      return {
        req: { skill: 'notes', course, lecture_ids: checkedLectures.map((u) => u.id), ...extra },
        note: `강의 ${n}개로 요점 정리`,
      };
    }
    if (mode === 'grader') {
      if (!round) return { req: null, note: '채점할 시험지가 아직 없어요. 먼저 시험을 출제하세요' };
      if (!submission) return { req: null, note: '제출 답안을 고르거나 첨부하세요' };
      return {
        req: { skill: 'grader', course, exam_id: round.exam.id, submission_id: submission.id, ...extra },
        note: `${fullTitle(round)} · ${submission.name}`,
      };
    }
    const attached = [...checkedLectures, ...checkedSubmissions];
    if (!prompt) return { req: null, note: '질문을 입력하세요' };
    if (attached.length > MAX_SOURCES) return { req: null, note: `자료는 최대 ${MAX_SOURCES}개까지 첨부할 수 있어요` };
    return {
      req: {
        mode: 'tutor',
        course,
        prompt,
        ...(attached.length ? { attachment_paths: attached.map((u) => u.path) } : {}),
        ...(model ? { model } : {}),
      },
      note: attached.length ? `자료 ${attached.length}개 참고` : '자료 없이 질문',
    };
  }

  async function send() {
    if (interviewing) return interview();
    const { req } = draft;
    if (!req || sending) return;
    setSendError(null);
    setSending(true);
    try {
      const { job, location } = await createJob(req, chatId);
      onTrack({
        job,
        location,
        ...('skill' in req && req.skill === 'grader' ? { examId: req.exam_id } : {}),
      });
      onChat(job.chat_id);
      setChanges((n) => n + 1);
      setText('');
    } catch (e) {
      setSendError(toErrorInfo(e));
    } finally {
      setSending(false);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter while a Korean IME is composing only commits the syllable (Safari reports keyCode 229).
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
    e.preventDefault();
    void send();
  }

  const selected = mode === 'tutor' ? [...checkedLectures, ...checkedSubmissions] : checkedLectures;
  const openedChat = chats.data?.find((c) => c.id === chatId);
  const sourceError = uploadError ?? sources.error;

  return (
    <div className="flex min-h-full flex-col lg:h-full lg:flex-row">
      <input
        ref={picker}
        type="file"
        multiple
        accept={ACCEPT}
        tabIndex={-1}
        aria-hidden
        className="sr-only"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = '';
          void addFiles(files, 'submission', true);
        }}
      />

      <section aria-label="작업 공간" className="flex min-w-0 flex-1 flex-col lg:min-h-0">
        <div className="flex-1 px-6 py-8 lg:overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl">
            {interviewing ? (
              <InterviewPanel course={course} files={byKind.lecture} selected={checkedLectures}
                session={session} busy={sending} pending={pending} canStart={canInterview}
                onStart={() => void interview()} onOpen={id => void interview('answer', id)} />
            ) : chatId === null ? (
              <Welcome onMode={chooseMode} />
            ) : (
              <>
                <div className="flex items-center gap-3">
                  <h2 className="min-w-0 truncate text-lg font-semibold text-slate-900">{openedChat ? chatTitle(openedChat) : '대화'}</h2>
                  {waiting ? (
                    <span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700">
                      진행 중 {waiting}
                    </span>
                  ) : null}
                </div>
                {chat.error ? <ErrorNotice info={chat.error} className="mt-4" /> : null}
                {chat.loading && !chat.data ? <Spinner className="mt-6 h-5 w-5" /> : null}
                <ul className="mt-4 space-y-3">
                  {turns.map((t, i) => (
                    <li key={t.job.job_id} ref={i === turns.length - 1 ? lastTurn : undefined}>
                      <JobCard turn={t} rounds={rounds} onOpenExams={onOpenExams} />
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </div>

        <div className="sticky bottom-0 bg-white px-6 pb-5 pt-2">
          <div className="mx-auto w-full max-w-3xl">
            {mode === 'grader' ? (
              <GradeBar
                rounds={rounds}
                round={round}
                loading={exams.loading}
                submissions={byKind.submission}
                submission={submission}
                uploading={progress !== null}
                onRound={setExamId}
                onSubmission={setSubmissionId}
                onAttach={() => picker.current?.click()}
              />
            ) : null}
            {exams.error && mode === 'grader' ? <ErrorNotice info={exams.error} className="mb-2" /> : null}
            {interviewing && session?.status === 'active' && (
              <div className="mb-3 flex flex-wrap gap-2">
                {Object.entries(interviewActions).map(([action, label]) =>
                  <button key={action} className={chip} disabled={sending}
                    onClick={() => void interview(action as InterviewAction)}>{label}</button>)}
              </div>
            )}
            {mode !== 'grader' && !(interviewing && session) && selected.length ? (
              <button type="button" onClick={() => setAddingSources(true)} className={`${chip} mb-3 flex max-w-full gap-2`}>
                <span className="shrink-0 font-medium">선택한 자료 {selected.length}개</span>
                <span className="truncate text-slate-500">{selected.map((f) => f.name).join(', ')}</span>
              </button>
            ) : null}
            {sourceError && !addingSources ? <ErrorNotice info={sourceError} className="mb-2" /> : null}
            {sendError ? <ErrorNotice info={sendError} className="mb-2" /> : null}

            <div className="rounded-[28px] bg-[#f0f4f9] px-4 pb-3 pt-3 transition focus-within:bg-[#e9eef6]">
              <textarea
                value={interviewing ? answer : text}
                disabled={interviewing && (sending || session?.status === 'ended')}
                onChange={(e) => (interviewing ? setAnswer : setText)(e.target.value)}
                onKeyDown={onKeyDown}
                rows={2}
                maxLength={MAX_PROMPT + 200}
                aria-label={`${MODES[mode].label} 요청 내용`}
                placeholder={interviewing && session ? session.status === 'ended' ? '인터뷰를 마쳤어요' : '답이나 궁금한 점을 적어 주세요' : MODES[mode].placeholder}
                className="field-sizing-content max-h-48 min-h-12 w-full resize-none bg-transparent px-2 py-1 text-[15px] leading-6 outline-none placeholder:text-slate-400"
              />
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <ModeMenu mode={mode} onChange={chooseMode} />
                <span
                  aria-live="polite"
                  className={`ml-auto min-w-0 shrink-[999] truncate text-xs ${enabled ? 'text-slate-500' : 'text-slate-400'}`}
                >
                  {draft.note}
                </span>
                {catalog ? (
                  <ModelSelect
                    catalog={catalog}
                    mode={mode}
                    value={model}
                    onChange={(id) => setModelPick(id ? { mode, id } : null)}
                  />
                ) : null}
                <button
                  type="button"
                  onClick={() => void send()}
                  disabled={!enabled || sending}
                  aria-label={`${MODES[mode].label} 요청 보내기`}
                  title={enabled ? undefined : draft.note}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-900 text-lg text-white transition hover:bg-slate-700 disabled:bg-slate-300"
                >
                  {sending ? '…' : '↑'}
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <ChatList
        chats={chats.data ?? []}
        current={interviewing ? null : chatId}
        loading={chats.loading}
        error={chats.error}
        disabled={sending}
        onAddSources={() => setAddingSources(true)}
        onOpen={openChat}
        onNew={() => openChat(null)}
        onDelete={(target) => void removeChat(target)}
      />

      {addingSources ? (
        <SourcesDialog
          tab={tab}
          onTab={setTab}
          files={byKind[tab]}
          counts={{ lecture: byKind.lecture.length, submission: byKind.submission.length }}
          checked={checked}
          onCheck={(id, on) => check([id], on)}
          onCheckAll={(on) => check(byKind[tab].map((u) => u.id), on)}
          progress={progress}
          loading={sources.loading && !sources.data}
          error={sourceError}
          onAddFiles={(files) => void addFiles(files, tab)}
          onClose={() => setAddingSources(false)}
        />
      ) : null}
    </div>
  );
}

function Welcome({ onMode }: { onMode: (m: Mode) => void }) {
  return (
    <div className="pt-[8vh] text-center">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900">무엇을 함께 공부할까요?</h1>
      <p className="mt-3 text-sm text-slate-500">자료 추가 버튼으로 자료를 고른 뒤, 아래 입력창에서 작업을 요청하세요.</p>
      <div className="mt-8 grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {MODE_KEYS.map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => onMode(k)}
            className="rounded-2xl bg-[#f0f4f9] px-4 py-4 text-left transition hover:bg-[#e3eaf5]"
          >
            <div className="text-sm font-semibold text-slate-900">{MODES[k].label}</div>
            {MODES[k].blurb ? <div className="mt-1 text-xs leading-5 text-slate-500">{MODES[k].blurb}</div> : null}
          </button>
        ))}
      </div>
    </div>
  );
}

function GradeBar({
  rounds,
  round,
  loading,
  submissions,
  submission,
  uploading,
  onRound,
  onSubmission,
  onAttach,
}: {
  rounds: Round[];
  round: Round | null;
  loading: boolean;
  submissions: SourceFile[];
  submission: SourceFile | null;
  uploading: boolean;
  onRound: (examId: string) => void;
  onSubmission: (id: string) => void;
  onAttach: () => void;
}) {
  const field = 'min-w-0 rounded-lg bg-white px-2 py-1 text-sm text-slate-800 ring-1 ring-slate-200 outline-none focus:ring-blue-400';
  return (
    <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-sm">
      <label className="flex min-w-0 items-center gap-2">
        <span className="shrink-0 text-xs font-medium text-slate-500">대상 시험지</span>
        <select
          value={round?.exam.id ?? ''}
          onChange={(e) => onRound(e.target.value)}
          disabled={rounds.length === 0}
          className={field}
        >
          {rounds.length === 0 ? <option value="">{loading ? '불러오는 중…' : '출제된 시험지 없음'}</option> : null}
          {rounds.map((r) => (
            <option key={r.exam.id} value={r.exam.id}>
              {fullTitle(r)}
            </option>
          ))}
        </select>
      </label>
      <label className="flex min-w-0 flex-1 items-center gap-2">
        <span className="shrink-0 text-xs font-medium text-slate-500">제출 답안</span>
        <select
          value={submission?.id ?? ''}
          onChange={(e) => onSubmission(e.target.value)}
          className={`${field} max-w-[16rem] flex-1`}
        >
          <option value="" disabled>
            {submissions.length ? '답안 선택' : '올린 답안 없음'}
          </option>
          {submissions.map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        onClick={onAttach}
        disabled={uploading}
        className="shrink-0 rounded-full px-3 py-1 text-xs font-medium text-blue-700 ring-1 ring-inset ring-blue-200 transition hover:bg-blue-50 disabled:opacity-50"
      >
        {uploading ? '올리는 중…' : '+ 답안 첨부'}
      </button>
    </div>
  );
}

function ModelSelect({
  catalog,
  mode,
  value,
  onChange,
}: {
  catalog: ModelCatalog;
  mode: Mode;
  value: string | null;
  onChange: (id: string | null) => void;
}) {
  const auto = catalog.defaults[mode]?.label;
  return (
    <select
      value={value ?? ''}
      onChange={(e) => onChange(e.target.value || null)}
      aria-label="모델 선택"
      title={value ? '기본 모델 대신 선택한 모델로 보냅니다' : '작업 종류에 맞는 기본 모델을 씁니다'}
      className="h-8 min-w-[5rem] max-w-[10rem] cursor-pointer truncate rounded-full bg-white/70 pl-3 pr-2 text-xs text-slate-700 ring-1 ring-inset ring-slate-200 outline-none transition hover:bg-white focus:ring-blue-400"
    >
      <option value="">{auto ? `자동 (${auto})` : '자동'}</option>
      {catalog.choices.map((c) => (
        <option key={c.id} value={c.id}>
          {c.label}
        </option>
      ))}
    </select>
  );
}

function ModeMenu({ mode, onChange }: { mode: Mode; onChange: (m: Mode) => void }) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    items.current[MODE_KEYS.indexOf(mode)]?.focus();
    const onPointerDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => document.removeEventListener('pointerdown', onPointerDown);
    // Focus moves to the chosen item when the menu opens, not on every mode change.
  }, [open]);

  function close() {
    setOpen(false);
    button.current?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (!open) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      close();
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const at = items.current.indexOf(document.activeElement as HTMLButtonElement);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      items.current[(at + step + MODE_KEYS.length) % MODE_KEYS.length]?.focus();
    } else if (e.key === 'Tab') {
      setOpen(false);
    }
  }

  return (
    <div ref={root} onKeyDown={onKeyDown} className="relative">
      <button
        ref={button}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label={`모드 바꾸기, 지금은 ${MODES[mode].label}`}
        title="같은 대화 안에서도 모드를 바꿀 수 있어요"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        className="flex h-9 items-center gap-1.5 whitespace-nowrap rounded-full bg-[#d3e3fd] pl-4 pr-3 text-sm font-medium text-slate-900 transition hover:bg-[#c2d7fb]"
      >
        {MODES[mode].label}
        <svg aria-hidden viewBox="0 0 24 24" className={`h-4 w-4 transition ${open ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open ? (
        <div
          id={menuId}
          role="menu"
          aria-label="작업 종류"
          className="absolute bottom-full left-0 z-20 mb-2 w-72 rounded-2xl bg-white p-1.5 shadow-lg ring-1 ring-slate-200"
        >
          {MODE_KEYS.map((k, i) => (
            <button
              key={k}
              ref={(el) => {
                items.current[i] = el;
              }}
              type="button"
              role="menuitemradio"
              aria-checked={k === mode}
              tabIndex={-1}
              onClick={() => {
                onChange(k);
                close();
              }}
              className={`flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left outline-none transition hover:bg-[#f0f4f9] focus:bg-[#f0f4f9] ${
                k === mode ? 'bg-[#eef3fd]' : ''
              }`}
            >
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-slate-900">{MODES[k].label}</span>
                {MODES[k].blurb ? <span className="block text-xs text-slate-500">{MODES[k].blurb}</span> : null}
              </span>
              <span aria-hidden className={`mt-0.5 text-sm text-blue-600 ${k === mode ? '' : 'invisible'}`}>
                ✓
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

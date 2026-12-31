// API client for the Study Agent OS backend. Field names follow API_SPEC.md.

// Unset: same origin as the page, reaching the backend through the Vite proxy.
export const API_BASE = (import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/\/+$/, '');

export type RecordType = 'sample' | 'live';
/** The dashboard only reads and writes live records; every request sends this. */
export const RECORD_TYPE = 'live' satisfies RecordType;
export type Skill = 'examiner' | 'grader' | 'wiki_curator' | 'tutor' | 'notes';
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'timed_out';
export const TERMINAL_STATUSES: JobStatus[] = ['succeeded', 'failed', 'timed_out'];

export interface Course {
  id: string;
  title: string;
  /** Hidden from the course lists only; the course stays fully usable on the server. */
  archived: boolean;
}

export interface NewCourse {
  display_name: string;
  course_id?: string;
  /** Saved as the course's exam_guide.md; sent only when non-blank. */
  exam_guide?: string;
}

/** Longest exam_guide.md the server accepts, in characters. */
export const GUIDE_MAX = 20000;

export interface Upload {
  id: string;
  course: string;
  record_type: RecordType;
  kind: 'lecture' | 'submission';
  original_name: string;
  path: string;
  media_type: string;
  size_bytes: number;
}

/** A lecture or submission file that exists in the vault (GET /api/courses/{course}/sources). */
export interface Source {
  id: string;
  kind: Upload['kind'];
  record_type: RecordType;
  path: string;
  media_type: string;
  size_bytes: number;
  modified_at: string;
  /** The uploaded file's name; null for files added before names were kept or placed in the vault by hand. */
  original_name: string | null;
  /** Set for MD and PDF only. */
  download_url: string | null;
}

export interface Artifact {
  kind: 'exam' | 'feedback' | 'wiki' | 'weakness_log' | 'note';
  id: string | null;
  scope: 'course' | 'vault';
  path: string;
  media_type: string;
  download_url: string | null;
}

/** Skills whose model the server routes; GET /api/models keys its defaults by these names. */
export type ModelSkill = 'examiner' | 'grader' | 'tutor' | 'interviewer' | 'notes';

export interface ModelChoice {
  id: string;
  label: string;
  provider: string;
  model: string;
}

/** A skill's automatic route: `choice` answers first, `fallback` only when it is out of credit or quota. */
export interface ModelDefault {
  choice: string;
  label: string;
  reasoning: string | null;
  fallback: string | null;
}

export interface ModelCatalog {
  choices: ModelChoice[];
  defaults: Partial<Record<ModelSkill, ModelDefault>>;
}

/** The routed model that produced a result. `fallback_from` names the default it stood in for. */
export interface AnsweredBy {
  id: string;
  label: string;
  reasoning: string | null;
  fallback_from: string | null;
}

export interface JobResult {
  artifacts: Artifact[];
  changed: boolean;
  grading_status: GradingStatus | null;
  answer?: string;
  /** Absent when the server runs without model routing. */
  answered_by?: AnsweredBy;
}

export interface ErrorBody {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

export interface Job {
  job_id: string;
  skill: Skill;
  course: string;
  record_type: RecordType;
  status: JobStatus;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  result: JobResult | null;
  error: ErrorBody | null;
}

export type Priority = 'high' | 'medium' | 'low';

export interface WikiIssue {
  issue_id: string;
  title: string;
  record_type: RecordType;
  origin: 'phase1' | 'curator' | 'chat';
  /** How much the student wants it reviewed. */
  priority: Priority;
  status: 'open' | 'resolved';
  notes: string;
  feedback_ids: string[];
  /** The chats that showed it, each with the student's own words. */
  chats: { chat_id: string; signal: 'wrong_claim' | 'said_confused' | 'asked_again'; quote: string; observed_at: string }[];
  count: number;
  distinct_submission_count: number;
  is_recurring: boolean;
}

export interface WikiSnapshot {
  schema_version: number;
  course: string;
  unknowns: WikiIssue[];
  misconceptions: WikiIssue[];
  recurring_mistakes: WikiIssue[];
}

export type GradingStatus = 'graded' | 'manual_review_required';

export interface ExamFeedback {
  id: string;
  submission_id: string;
  created_at: string;
  status: GradingStatus;
  total_awarded: number | null;
  total_possible: number;
  download_url: string;
}

export type RecallStage = 3 | 7 | 30;

export interface CourseExam {
  id: string;
  record_type: RecordType;
  created_at: string;
  question_count: number;
  total_possible: number;
  download_url: string;
  /** Set on an exam the planner made by itself. */
  recall: { week: number; stage: RecallStage; studied_on: string } | null;
  /** Oldest first. */
  feedbacks: ExamFeedback[];
}

/** One saved conversation of a course. */
export interface Chat {
  id: string;
  record_type: RecordType;
  /** Its first request's text; empty when that request had none. */
  title: string;
  /** The first request's skill, which names a chat without a title. */
  skill: Skill;
  turns: number;
  running: boolean;
  updated_at: string;
}

/** One request of a chat, with its job. */
export interface Turn {
  job: Job;
  prompt: string | null;
  /** Set for grading only. */
  exam_id: string | null;
  /** The lectures and answers the request was sent with. */
  source_ids: string[];
}

export interface ChatDetail {
  id: string;
  /** Oldest first. */
  turns: Turn[];
}

export type JobRequest =
  | {
      skill: 'examiner';
      course: string;
      lecture_ids: string[];
      prompt?: string;
      model?: string;
    }
  | {
      skill: 'grader';
      course: string;
      exam_id: string;
      submission_id: string;
      prompt?: string;
      model?: string;
    }
  | {
      skill: 'notes';
      course: string;
      lecture_ids: string[];
      prompt?: string;
      model?: string;
    }
  | {
      mode: 'tutor';
      course: string;
      prompt: string;
      attachment_paths?: string[];
      model?: string;
    };

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

// Maps the MIME type the server expects to each allowed extension (API_SPEC.md 업로드).
const MIME_BY_EXT: Record<string, string> = {
  pdf: 'application/pdf',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  txt: 'text/plain',
  md: 'text/markdown',
};

export const ACCEPT = Object.keys(MIME_BY_EXT)
  .map((ext) => `.${ext}`)
  .join(',');

export function mimeFor(name: string): string | null {
  const dot = name.lastIndexOf('.');
  if (dot < 0) return null;
  return MIME_BY_EXT[name.slice(dot + 1).toLowerCase()] ?? null;
}

export function absoluteUrl(path: string): string {
  return new URL(path, API_BASE).toString();
}

async function failure(res: Response): Promise<ApiError> {
  const body = (await res.json().catch(() => null)) as { error?: ErrorBody } | null;
  return new ApiError(
    res.status,
    body?.error?.code ?? 'http_error',
    body?.error?.message ?? `HTTP ${res.status}`,
    body?.error?.details ?? {},
  );
}

async function send(url: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    // A CORS rejection also lands here, so the message names both possibilities.
    throw new ApiError(0, 'network_error', '백엔드에 연결할 수 없습니다.');
  }
  if (!res.ok) throw await failure(res);
  return res;
}

export async function getCourses(): Promise<Course[]> {
  const res = await send(absoluteUrl('/api/courses'));
  const { courses } = (await res.json()) as { courses: (Omit<Course, 'archived'> & { archived?: boolean })[] };
  return courses.map((c) => ({ ...c, archived: c.archived === true }));
}

export async function createCourse(body: NewCourse): Promise<Course> {
  const res = await send(absoluteUrl('/api/courses'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return (await res.json()) as Course;
}

export async function setCourseArchived(id: string, archived: boolean): Promise<Course> {
  const res = await send(absoluteUrl(`/api/courses/${encodeURIComponent(id)}`), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ archived }),
  });
  return (await res.json()) as Course;
}

function guideUrl(course: string): string {
  return absoluteUrl(`/api/courses/${encodeURIComponent(course)}/exam-guide`);
}

/** Returns the course's exam_guide.md, or '' when it has none. */
export async function getExamGuide(course: string): Promise<string> {
  const res = await send(guideUrl(course));
  return ((await res.json()) as { content: string }).content;
}

export async function saveExamGuide(course: string, content: string): Promise<string> {
  const res = await send(guideUrl(course), {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content }),
  });
  return ((await res.json()) as { content: string }).content;
}

export async function getWiki(course: string): Promise<WikiSnapshot> {
  const res = await send(absoluteUrl(`/api/courses/${encodeURIComponent(course)}/wiki`));
  return (await res.json()) as WikiSnapshot;
}

export async function setPriority(course: string, issueId: string, priority: Priority): Promise<void> {
  await send(absoluteUrl(`/api/courses/${encodeURIComponent(course)}/wiki/${encodeURIComponent(issueId)}`), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ record_type: RECORD_TYPE, priority }),
  });
}

export type WeekStatus = 'planned' | 'in_progress' | 'done';

export interface Recall {
  stage: RecallStage;
  due_on: string;
  /** passed: never made, because its day was over when the week was finished or a later stage was due as well. */
  state: 'scheduled' | 'due' | 'making' | 'ready' | 'retrying' | 'failed' | 'no_lecture' | 'passed';
  exam_id: string | null;
}

export interface PlannerWeek {
  week: number;
  progress: string;
  difficulty: Priority | null;
  studied_on: string | null;
  status: WeekStatus;
  recalls: Recall[];
}

export interface Planner {
  /** Null until the student chooses a number of weeks. */
  weeks: number | null;
  rows: PlannerWeek[];
}

export type WeekChange = Partial<Pick<PlannerWeek, 'progress' | 'difficulty' | 'studied_on' | 'status'>>;

async function planner(course: string, method: 'GET' | 'PUT' | 'PATCH', path = '', body?: object): Promise<Planner> {
  const res = await send(absoluteUrl(`/api/courses/${encodeURIComponent(course)}/planner${path}`), {
    method,
    ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
  });
  return (await res.json()) as Planner;
}

export const getPlanner = (course: string) => planner(course, 'GET');
export const setPlannerWeeks = (course: string, weeks: number) => planner(course, 'PUT', '', { weeks });
export const changeWeek = (course: string, week: number, change: WeekChange) => planner(course, 'PATCH', `/${week}`, change);

export interface RecallNotice {
  exam_id: string;
  course: string;
  course_title: string;
  week: number;
  stage: RecallStage;
  created_at: string;
  read: boolean;
}

export interface RecallInbox {
  unread: number;
  /** Newest first. */
  items: RecallNotice[];
}

export async function getRecalls(): Promise<RecallInbox> {
  return (await (await send(absoluteUrl('/api/recalls'))).json()) as RecallInbox;
}

export async function readRecalls(examIds: string[]): Promise<RecallInbox> {
  const res = await send(absoluteUrl('/api/recalls/read'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ exam_ids: examIds }),
  });
  return (await res.json()) as RecallInbox;
}

/** Every exam of the course, both record types, oldest first. */
export async function getExams(course: string): Promise<CourseExam[]> {
  const res = await send(absoluteUrl(`/api/courses/${encodeURIComponent(course)}/exams`));
  return ((await res.json()) as { exams: CourseExam[] }).exams;
}

/** Every lecture and submission file of the course, both record types, oldest first. */
export async function getSources(course: string): Promise<Source[]> {
  const res = await send(absoluteUrl(`/api/courses/${encodeURIComponent(course)}/sources`));
  return ((await res.json()) as { sources: Source[] }).sources;
}

function chatsUrl(course: string, id = ''): string {
  return absoluteUrl(`/api/courses/${encodeURIComponent(course)}/chats${id && `/${encodeURIComponent(id)}`}`);
}

/** The course's live chats, most recently used first. */
export async function getChats(course: string): Promise<Chat[]> {
  const res = await send(chatsUrl(course));
  return ((await res.json()) as { chats: Chat[] }).chats.filter((c) => c.record_type === RECORD_TYPE);
}

export async function getChat(course: string, id: string): Promise<ChatDetail> {
  const res = await send(chatsUrl(course, id));
  return (await res.json()) as ChatDetail;
}

export async function deleteChat(course: string, id: string): Promise<void> {
  await send(chatsUrl(course, id), { method: 'DELETE' });
}

export async function getModels(): Promise<ModelCatalog> {
  const res = await send(absoluteUrl('/api/models'));
  return (await res.json()) as ModelCatalog;
}

export async function uploadFile(
  file: File,
  opts: { course: string; kind: 'lecture' | 'submission' },
): Promise<Upload> {
  const mime = mimeFor(file.name);
  if (!mime) {
    throw new ApiError(415, 'unsupported_media', '지원하지 않는 확장자입니다.');
  }
  // Re-wrap the file so the part carries the MIME type matched to its extension.
  const typed = new File([file], file.name, { type: mime });
  const form = new FormData();
  form.append('course', opts.course);
  form.append('record_type', RECORD_TYPE);
  form.append('kind', opts.kind);
  form.append('file', typed, file.name);
  const res = await send(absoluteUrl('/api/uploads'), { method: 'POST', body: form });
  return (await res.json()) as Upload;
}

/** Submits a job to a chat, or to a new one when `chat` is null, and returns the Location the server gave for polling. */
export async function createJob(
  req: JobRequest,
  chat: string | null,
): Promise<{ job: Job & { chat_id: string }; location: string }> {
  const res = await send(absoluteUrl('/api/jobs'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...req, record_type: RECORD_TYPE, chat_id: chat ?? 'new' }),
  });
  const location = res.headers.get('Location');
  if (!location) {
    throw new ApiError(res.status, 'missing_location', '작업 위치(Location)를 받지 못했습니다.');
  }
  return {
    job: (await res.json()) as Job & { chat_id: string },
    location: new URL(location, API_BASE).toString(),
  };
}

export async function fetchJob(location: string): Promise<Job> {
  const res = await send(location);
  return (await res.json()) as Job;
}

export async function fetchText(url: string): Promise<string> {
  const res = await send(url);
  return res.text();
}

/** Downloads the PDF rendering of a Markdown file. Errors (for example 422 pdf_page_limit) surface as ApiError. */
export async function downloadPdf(downloadUrl: string, filename: string): Promise<void> {
  const res = await send(absoluteUrl(`${downloadUrl}?format=pdf`));
  const href = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export const interviewActions = {
  hint: '힌트', explain: '여기부터 설명', back: '원래 질문으로', skip: '넘기기', end: '인터뷰 종료',
};
export type InterviewAction = keyof typeof interviewActions | 'answer';
export const summaryLabels = {
  independent: '혼자 해낸 것', fixed_with_help: '도움을 받아 고친 것',
  still_stuck: '아직 막힌 것', not_asked: '아직 안 물어본 것',
};
interface InterviewBase {
  id: string;
  lecture_ids: string[];
  record_type: RecordType;
  updated_at: string;
}
export interface Interview extends InterviewBase {
  status: 'active' | 'ended';
  state: { scope: string; return_to: unknown[] };
  turns: {
    role: 'student' | 'assistant'; text: string; answered_by: { label: string } | null;
    evidence: { lecture_id: string; locator: string } | null;
  }[];
  summary: Record<keyof typeof summaryLabels, string[]> | null;
  next_question: string | null;
}
interface InterviewIssue {
  goal: string;
  priority: 'low' | 'normal';
  record_type: RecordType;
  history: {
    student: string; understood: string; remaining: string; support: string; next_question: string;
    path: string; turn: number; evidence: {locator: string; quote: string};
  }[];
}

async function interviewApi<T>(course: string, suffix: string, body?: object): Promise<T> {
  const url = absoluteUrl(`/api/courses/${encodeURIComponent(course)}/interview${suffix}`);
  const res = await send(url, body ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  } : {});
  return res.json();
}

export async function getInterviews(course: string) {
  const { sessions } = await interviewApi<{ sessions: (InterviewBase & {last_question: string; scope: string})[] }>(course, 's');
  return sessions.filter(s => s.record_type === RECORD_TYPE);
}

export async function getInterviewIssues(course: string) {
  const { issues } = await interviewApi<{issues: InterviewIssue[]}>(course, '-weaknesses');
  return issues.filter(i => i.record_type === RECORD_TYPE);
}

export function getInterview(course: string, id: string) {
  return interviewApi<Interview>(course, 's/' + encodeURIComponent(id));
}

export async function sendInterview(course: string, session: Interview | null, ids: string[],
  action: InterviewAction, message: string, model: string | null) {
  const suffix = session ? `s/${session.id}/turns` : 's';
  const { session_id, job } = await interviewApi<{session_id: string; job: {job_id: string}}>(course, suffix, {
    ...(session ? { action, revision: session.turns.length } : { lecture_ids: ids, record_type: RECORD_TYPE }),
    message, ...(model ? { model } : {}),
  });
  for (;;) {
    const current = await fetchJob(absoluteUrl('/api/jobs/' + job.job_id));
    if (current.status === 'succeeded') return getInterview(course, session_id);
    if (TERMINAL_STATUSES.includes(current.status)) {
      throw new ApiError(422, current.error?.code ?? 'runner_failed', current.error?.message ?? '');
    }
    await new Promise(resolve => window.setTimeout(resolve, 750));
  }
}

export type Backend = 'fixture' | 'direct' | 'claude_cli' | 'codex_cli' | 'hermes';
/** Backends a user can choose; fixture is only the fallback when nothing is configured. */
export type ChosenBackend = Exclude<Backend, 'fixture'>;
export type Provider = 'openai' | 'anthropic' | 'openai_compatible';
export type SettingsSource = 'user_config' | 'env';

export interface AvatarProfile {
  avatar_url: string;
  has_custom_avatar: boolean;
}

/** GET /api/settings. Never carries the API key itself, only its mask. */
export interface Settings extends AvatarProfile {
  needs_setup: boolean;
  /** The stored user_config.json could not be read, so .env values apply. */
  config_error: boolean;
  sources: { llm: SettingsSource; vault: SettingsSource; branding: SettingsSource };
  branding: { app_name: string | null; workspace_name: string | null };
  llm: {
    backend: Backend;
    direct: {
      provider: Provider;
      base_url: string | null;
      model: string | null;
      has_api_key: boolean;
      api_key_masked: string | null;
    };
    claude_cli: { model: string | null };
    codex_cli: { model: string | null };
  };
  detected: { claude: boolean; codex: boolean; hermes: boolean };
  vault: { path: string | null; ready: boolean; workspace_default: string };
}

export interface LlmPatch {
  backend: ChosenBackend;
  /** api_key omitted keeps the stored key while the provider stays the same, "" clears it. */
  direct: { provider: Provider; base_url: string | null; model: string | null; api_key?: string };
  claude_cli: { model: string | null };
  codex_cli: { model: string | null };
}

export interface SettingsPatch {
  branding?: Settings['branding'];
  llm?: LlmPatch;
  vault_path?: string;
}

export type LlmTestResult =
  | { ok: true; backend: Backend; latency_ms: number }
  | { ok: false; backend: Backend; error: string; message: string };

export interface VaultCheck {
  path: string;
  exists: boolean;
  is_dir: boolean;
  writable: boolean;
  obsidian: boolean;
  initialized: boolean;
  error: string | null;
}

export interface VaultInit {
  path: string;
  created: string[];
  existing: string[];
  validate: VaultCheck;
}

async function sendJson<T>(path: string, method: 'POST' | 'PUT', body: object): Promise<T> {
  const res = await send(absoluteUrl(path), {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return (await res.json()) as T;
}

export function avatarSrc(profile: AvatarProfile | null): string {
  if (!profile?.avatar_url) return '/avatar.svg';
  return profile.has_custom_avatar ? absoluteUrl(profile.avatar_url) : profile.avatar_url;
}

export async function updateAvatar(file: File | null): Promise<AvatarProfile> {
  const url = absoluteUrl('/api/settings/avatar');
  const request: RequestInit = { method: file ? 'POST' : 'DELETE' };
  if (file) {
    if (file.size > 2 * 1024 * 1024) throw new ApiError(413, 'avatar_too_large', '');
    const body = new FormData();
    body.append('file', file);
    request.body = body;
  }
  const response = await send(url, request);
  return (await response.json()) as AvatarProfile;
}

export async function getSettings(): Promise<Settings> {
  const res = await send(absoluteUrl('/api/settings'));
  return (await res.json()) as Settings;
}

/** Errors: 409 settings_busy while a job runs, 422 vault_invalid / vault_not_initialized. */
export function saveSettings(patch: SettingsPatch): Promise<Settings> {
  return sendJson('/api/settings', 'PUT', patch);
}

/** Tests the draft merged over the stored config; a missing api_key uses the stored key. */
export function testLlm(llm: LlmPatch): Promise<LlmTestResult> {
  return sendJson('/api/settings/test-llm', 'POST', { llm });
}

export function validateVault(path: string): Promise<VaultCheck> {
  return sendJson('/api/settings/vault/validate', 'POST', { path });
}

/** Creates only the missing pieces; never switches the active vault (saveSettings does). */
export function initVault(target: { path: string } | { use_workspace_default: true }): Promise<VaultInit> {
  return sendJson('/api/settings/vault/init', 'POST', target);
}

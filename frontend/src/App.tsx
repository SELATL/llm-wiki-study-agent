import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  avatarSrc,
  createCourse,
  fetchJob,
  getCourses,
  getSettings,
  getRecalls,
  readRecalls,
  RECORD_TYPE,
  setCourseArchived,
  TERMINAL_STATUSES,
  type Course,
  type NewCourse,
  type Settings,
  type RecallInbox,
} from './api';
import { SettingsModal } from './components/SettingsModal';
import { Sidebar, TopBar } from './components/Shell';
import { ErrorNotice } from './components/ui';
import { toErrorInfo, type ErrorInfo } from './lib/errors';
import { type Tracked } from './lib/derive';
import type { Place, Section } from './lib/nav';
import { changesData, displayName } from './lib/settings';
import { WeaknessWiki } from './pages/WeaknessWiki';
import { UploadPage, type UploadIntent } from './pages/UploadPage';
import { ExamPage } from './pages/ExamPage';
import { PlannerPage } from './pages/PlannerPage';

const STORAGE_KEY = `${import.meta.env.VITE_STORAGE_NAMESPACE}:v1`;
const DEFAULT_COURSE = '01_Sample_Course';
const POLL_MS = 900;
const MAX_TRACKED = 50;
const RECALL_POLL_MS = 20_000;

interface Persisted {
  /** Upload names from before the server kept them, by file id. Older saves hold them as an `uploads` list. */
  names: Record<string, string>;
  tracked: Tracked[];
  /** The chat open in each course, by course id. A course without one shows a new chat. */
  chats: Record<string, string>;
}

function rememberedNames(parsed: { names?: unknown; uploads?: unknown }): Record<string, string> {
  const names: Record<string, string> = {};
  const legacy = Array.isArray(parsed.uploads) ? (parsed.uploads as { id?: unknown; original_name?: unknown }[]) : [];
  const entries = [
    ...legacy.map((u) => [u?.id, u?.original_name] as const),
    ...Object.entries(parsed.names && typeof parsed.names === 'object' ? parsed.names : {}),
  ];
  for (const [id, name] of entries) {
    if (typeof id === 'string' && typeof name === 'string') names[id] = name;
  }
  return names;
}

// Jobs survive reloads, so polling resumes for unfinished jobs.
function loadState(): Persisted {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as { names?: unknown; uploads?: unknown; tracked?: unknown; chats?: unknown };
      return {
        names: rememberedNames(parsed),
        tracked: Array.isArray(parsed.tracked) ? (parsed.tracked as Tracked[]) : [],
        chats: parsed.chats && typeof parsed.chats === 'object' ? (parsed.chats as Record<string, string>) : {},
      };
    }
  } catch {
    // Corrupt storage is ignored; the dashboard starts empty.
  }
  return { names: {}, tracked: [], chats: {} };
}

// The selection stays on an active course whenever one exists.
function pick(preferred: string, active: Course[]): string {
  return active.length === 0 || active.some((c) => c.id === preferred) ? preferred : active[0].id;
}

function upsert(list: Course[], course: Course): Course[] {
  return list.some((c) => c.id === course.id)
    ? list.map((c) => (c.id === course.id ? course : c))
    : [...list, course].sort((a, b) => a.id.localeCompare(b.id));
}

export default function App() {
  const [courses, setCourses] = useState<Course[]>([]);
  const [place, setPlace] = useState<Place>({ course: DEFAULT_COURSE, section: 'wiki' });
  // Handed to the upload page once, by the navigation that opens it.
  const [intent, setIntent] = useState<UploadIntent | undefined>();
  // The exam a link opened. `at` makes a second click on the same link open it again.
  const [opened, setOpened] = useState<{ id: string; at: number } | null>(null);
  const [recalls, setRecalls] = useState<RecallInbox>({ unread: 0, items: [] });
  const [coursesError, setCoursesError] = useState<ErrorInfo | null>(null);
  const [coursesLoaded, setCoursesLoaded] = useState(false);
  const [state, setState] = useState<Persisted>(loadState);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [settingsError, setSettingsError] = useState<ErrorInfo | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // Bumped when saved settings change what the server serves, so courses and pages load again.
  const [dataVersion, setDataVersion] = useState(0);

  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  }, [state]);

  const loadSettings = (open: boolean) => {
    let alive = true;
    setSettingsError(null);
    getSettings().then(
      (s) => {
        if (!alive) return;
        setSettings(s);
        if (open && s.needs_setup) setSettingsOpen(true);
      },
      (e: unknown) => {
        if (alive) setSettingsError(toErrorInfo(e));
      },
    );
    return () => {
      alive = false;
    };
  };
  // Opens the settings by itself only on this first load, and only when the server asks for setup.
  useEffect(() => loadSettings(true), []);

  const name = displayName(settings);
  useEffect(() => {
    document.title = `${name} LLM Wiki · 학습 대시보드`;
  }, [name]);

  const onSettingsSaved = (next: Settings) => {
    if (changesData(settings, next)) setDataVersion((v) => v + 1);
    setSettings(next);
    if (!next.needs_setup) setSettingsOpen(false);
  };

  useEffect(() => {
    setCoursesError(null);
    getCourses().then(
      (list) => {
        setCourses(list);
        setCoursesLoaded(true);
        setPlace((p) => ({ ...p, course: pick(p.course, list.filter((c) => !c.archived)) }));
      },
      (e: unknown) => setCoursesError(toErrorInfo(e)),
    );
  }, [dataVersion]);

  // Recall exams are made without a request from this page, so the page asks for them.
  useEffect(() => {
    let alive = true;
    const load = () => getRecalls().then((r) => alive && setRecalls(r), () => null);
    void load();
    const timer = window.setInterval(load, RECALL_POLL_MS);
    window.addEventListener('focus', load);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', load);
    };
  }, [dataVersion]);

  // Poll every unfinished job through its Location URL until it reaches a terminal status.
  useEffect(() => {
    let alive = true;
    const timer = window.setInterval(async () => {
      const active = stateRef.current.tracked.filter((t) => !TERMINAL_STATUSES.includes(t.job.status));
      if (active.length === 0) return;
      const fresh = await Promise.all(
        active.map((t) => fetchJob(t.location).then(
          (job) => ({ id: t.job.job_id, job }),
          () => null, // keep the last known status; the next tick retries
        )),
      );
      if (!alive) return;
      const byId = new Map(fresh.flatMap((f) => (f ? [[f.id, f.job] as const] : [])));
      if (byId.size === 0) return;
      setState((s) => ({
        ...s,
        tracked: s.tracked.map((t) => {
          const job = byId.get(t.job.job_id);
          return job ? { ...t, job } : t;
        }),
      }));
    }, POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  const active = courses.filter((c) => !c.archived);
  const archived = courses.filter((c) => c.archived);
  const selected = pick(place.course, active);
  const at: Place = { course: selected, section: place.section };
  const title = courses.find((c) => c.id === selected)?.title ?? selected;
  // Pages query the selected course, so they render only once it is a real, active course.
  const ready = active.some((c) => c.id === selected);

  // Each place starts at the top, not at the scroll offset of the one before.
  const mainRef = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    mainRef.current?.scrollTo(0, 0);
  }, [selected, place.section]);

  const navigate = (to: Place, next?: UploadIntent) => {
    setPlace(to);
    setIntent(next);
    setOpened(null);
  };
  const openExam = (course: string, id: string) => {
    navigate({ course, section: 'exam' });
    setOpened({ id, at: Date.now() });
  };
  const recallVersion = recalls.items[0]?.exam_id ?? '';
  const go = (section: Section, next?: UploadIntent) => navigate({ course: selected, section }, next);

  const onCreateCourse = async (body: NewCourse) => {
    const created = await createCourse(body);
    setCourses((list) => upsert(list, created));
    navigate({ course: created.id, section: place.section });
  };
  const onSetArchived = async (id: string, hide: boolean) => {
    const updated = await setCourseArchived(id, hide);
    setCourses((list) => upsert(list, updated));
    if (updated.archived && updated.id === selected) {
      navigate({ course: active.find((c) => c.id !== updated.id)?.id ?? updated.id, section: place.section });
    }
  };

  const tracked = state.tracked.filter((t) => t.job.course === selected && t.job.record_type === RECORD_TYPE);

  const onTrack = (t: Tracked) => setState((s) => ({ ...s, tracked: [t, ...s.tracked].slice(0, MAX_TRACKED) }));

  const onChat = (id: string | null) =>
    setState((s) => {
      const { [selected]: _, ...others } = s.chats;
      return { ...s, chats: id ? { ...others, [selected]: id } : others };
    });

  return (
    <div className="flex h-full bg-[#f0f4f9] text-slate-800">
      <Sidebar
        name={name}
        avatar={settings ? avatarSrc(settings) : import.meta.env.VITE_AVATAR}
        profileName={settings?.branding.workspace_name}
        active={active}
        archived={archived}
        at={at}
        onNavigate={navigate}
        onCreateCourse={onCreateCourse}
        onSetArchived={onSetArchived}
        recalls={recalls}
        onReadRecalls={(ids) => void readRecalls(ids).then(setRecalls, () => null)}
        onOpenExam={openExam}
      />
      <div className="flex min-w-0 flex-1 flex-col bg-white md:my-2 md:mr-2 md:rounded-[28px]">
        <TopBar
          courseTitle={ready ? title : null}
          at={at}
          needsSetup={settings?.needs_setup === true}
          onSettings={() => setSettingsOpen(true)}
        />
        <main ref={mainRef} className="min-h-0 flex-1 overflow-y-auto">
          {coursesError ? (
            <div className="px-8 pt-6">
              <ErrorNotice info={coursesError} />
            </div>
          ) : null}
          {coursesLoaded && !ready && !coursesError ? (
            <div className="px-8 pt-10">
              <div className="rounded-3xl bg-[#f8fafd] p-8 text-slate-700 ring-1 ring-slate-200">
                <h2 className="text-lg font-semibold text-slate-900">아직 과목이 없습니다</h2>
                <p className="mt-2 text-sm leading-6">
                  왼쪽의 <span className="font-medium text-blue-700">+ 새 과목 추가</span>로 첫 과목을 만든 뒤 강의 자료를 올려 시작하세요.
                </p>
              </div>
            </div>
          ) : null}
          {ready && at.section === 'planner' ? (
            <PlannerPage
              key={`${selected}:${dataVersion}`}
              course={selected}
              recallVersion={recallVersion}
              onOpenExam={(id) => openExam(selected, id)}
            />
          ) : null}
          {ready && at.section === 'wiki' ? <WeaknessWiki key={`${selected}:${dataVersion}`} course={selected} /> : null}
          {ready && at.section === 'upload' ? (
            <UploadPage
              key={`${selected}:${dataVersion}`}
              course={selected}
              intent={intent}
              rememberedNames={state.names}
              tracked={tracked}
              onTrack={onTrack}
              chatId={state.chats[selected] ?? null}
              onChat={onChat}
              onOpenExams={() => go('exam')}
            />
          ) : null}
          {ready && at.section === 'exam' ? (
            <ExamPage
              key={`${selected}:${dataVersion}:${opened?.at ?? ''}`}
              openId={opened?.id ?? null}
              recallVersion={recallVersion}
              course={selected}
              courseTitle={title}
              tracked={tracked}
              onUpload={(next) => go('upload', next)}
              onWiki={() => go('wiki')}
            />
          ) : null}
        </main>
      </div>
      {settingsOpen ? (
        <SettingsModal
          saved={settings}
          loadError={settingsError}
          onRetry={() => loadSettings(false)}
          onSaved={onSettingsSaved}
          onAvatar={(photo) => setSettings((current) => current && { ...current, ...photo })}
          onClose={() => setSettingsOpen(false)}
        />
      ) : null}
    </div>
  );
}

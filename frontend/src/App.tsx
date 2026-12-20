import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  createCourse,
  fetchJob,
  getCourses,
  RECORD_TYPE,
  setCourseArchived,
  TERMINAL_STATUSES,
  type Course,
  type NewCourse,
} from './api';
import { Sidebar, TopBar } from './components/Shell';
import { ErrorNotice } from './components/ui';
import { toErrorInfo, type ErrorInfo } from './lib/errors';
import { type Tracked } from './lib/derive';
import type { Place, Section } from './lib/nav';
import { WeaknessWiki } from './pages/WeaknessWiki';
import { UploadPage, type UploadIntent } from './pages/UploadPage';
import { ExamPage } from './pages/ExamPage';

const STORAGE_KEY = `${import.meta.env.VITE_STORAGE_NAMESPACE}:v1`;
const DEFAULT_COURSE = '01_Sample_Course';
const POLL_MS = 900;
const MAX_TRACKED = 50;

interface Persisted {
  /** Upload names from before the server kept them, by file id. Older saves hold them as an `uploads` list. */
  names: Record<string, string>;
  tracked: Tracked[];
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
      const parsed = JSON.parse(raw) as { names?: unknown; uploads?: unknown; tracked?: unknown };
      return {
        names: rememberedNames(parsed),
        tracked: Array.isArray(parsed.tracked) ? (parsed.tracked as Tracked[]) : [],
      };
    }
  } catch {
    // Corrupt storage is ignored; the dashboard starts empty.
  }
  return { names: {}, tracked: [] };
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
  const [coursesError, setCoursesError] = useState<ErrorInfo | null>(null);
  const [state, setState] = useState<Persisted>(loadState);

  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  }, [state]);

  useEffect(() => {
    getCourses().then(
      (list) => {
        setCourses(list);
        setPlace((p) => ({ ...p, course: pick(p.course, list.filter((c) => !c.archived)) }));
      },
      (e: unknown) => setCoursesError(toErrorInfo(e)),
    );
  }, []);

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

  // Each place starts at the top, not at the scroll offset of the one before.
  const mainRef = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    mainRef.current?.scrollTo(0, 0);
  }, [selected, place.section]);

  const navigate = (to: Place, next?: UploadIntent) => {
    setPlace(to);
    setIntent(next);
  };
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

  return (
    <div className="flex h-full bg-[#f0f4f9] text-slate-800">
      <Sidebar
        active={active}
        archived={archived}
        at={at}
        onNavigate={navigate}
        onCreateCourse={onCreateCourse}
        onSetArchived={onSetArchived}
      />
      <div className="flex min-w-0 flex-1 flex-col bg-white md:my-2 md:mr-2 md:rounded-[28px]">
        <TopBar courseTitle={title} at={at} />
        <main ref={mainRef} className="min-h-0 flex-1 overflow-y-auto">
          {coursesError ? (
            <div className="px-8 pt-6">
              <ErrorNotice info={coursesError} />
            </div>
          ) : null}
          {at.section === 'wiki' ? <WeaknessWiki key={selected} course={selected} /> : null}
          {at.section === 'upload' ? (
            <UploadPage
              key={selected}
              course={selected}
              intent={intent}
              rememberedNames={state.names}
              tracked={tracked}
              onTrack={onTrack}
              onOpenExams={() => go('exam')}
            />
          ) : null}
          {at.section === 'exam' ? (
            <ExamPage
              key={selected}
              course={selected}
              courseTitle={title}
              tracked={tracked}
              onUpload={(next) => go('upload', next)}
              onWiki={() => go('wiki')}
            />
          ) : null}
        </main>
      </div>
    </div>
  );
}

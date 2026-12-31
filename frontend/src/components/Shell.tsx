import type { Course, NewCourse, RecallInbox } from '../api';
import { SECTIONS, type Place } from '../lib/nav';
import { ArchivedCourses, CourseTree } from './CourseManager';
import { RecallInboxButton } from './RecallInbox';

export function Sidebar({
  name,
  avatar,
  profileName,
  active,
  archived,
  at,
  onNavigate,
  onCreateCourse,
  onSetArchived,
  recalls,
  onReadRecalls,
  onOpenExam,
}: {
  name: string;
  avatar: string;
  profileName?: string | null;
  active: Course[];
  archived: Course[];
  at: Place;
  onNavigate: (to: Place) => void;
  onCreateCourse: (body: NewCourse) => Promise<void>;
  onSetArchived: (id: string, archived: boolean) => Promise<void>;
  recalls: RecallInbox;
  onReadRecalls: (examIds: string[]) => void;
  onOpenExam: (course: string, examId: string) => void;
}) {
  return (
    <aside className="flex w-64 shrink-0 flex-col overflow-y-auto bg-[#f0f4f9] px-3 py-5">
      <div className="flex items-center gap-3 px-3 pb-6">
        <img src={avatar} alt="프로필 사진" className="h-11 w-11 shrink-0 rounded-full bg-white object-cover ring-1 ring-slate-200" />
        <div className="min-w-0">
          <div className="truncate font-semibold leading-tight text-slate-900" title={name}>{name}</div>
          <div className="mt-0.5 truncate text-xs text-blue-700">{profileName || 'LLM Wiki'}</div>
        </div>
      </div>

      <CourseTree
        courses={active}
        at={at}
        onNavigate={onNavigate}
        onCreate={onCreateCourse}
        onArchive={(id) => onSetArchived(id, true)}
      />

      <div className="mt-auto pt-6">
        <ArchivedCourses courses={archived} onRestore={(id) => onSetArchived(id, false)} />
      </div>

      <RecallInboxButton avatar={avatar} inbox={recalls} onRead={onReadRecalls} onOpenExam={onOpenExam} />
    </aside>
  );
}

export function TopBar({
  courseTitle,
  at,
  needsSetup,
  onSettings,
}: {
  /** null while there is no course to show yet. */
  courseTitle: string | null;
  at: Place;
  needsSetup: boolean;
  onSettings: () => void;
}) {
  const section = SECTIONS.find((s) => s.key === at.section)!;
  return (
    <header className="flex h-16 shrink-0 items-center border-b border-slate-100 px-6">
      <nav aria-label="현재 위치">
        <ol className="flex min-w-0 items-center gap-2 text-sm">
          {courseTitle === null ? (
            <li aria-current="page" className="font-semibold text-slate-900">시작하기</li>
          ) : (
            <>
              <li className="min-w-0 truncate font-semibold text-slate-900">{courseTitle}</li>
              <li aria-hidden className="text-slate-300">
                ›
              </li>
              <li aria-current="page" className="shrink-0 text-slate-600">
                {section.label}
              </li>
            </>
          )}
        </ol>
      </nav>
      <button
        type="button"
        onClick={onSettings}
        className="ml-auto flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
      >
        ⚙️ 설정
        {needsSetup ? <span className="rounded-full bg-amber-100 px-1.5 text-xs text-amber-800">연결 필요</span> : null}
      </button>
    </header>
  );
}

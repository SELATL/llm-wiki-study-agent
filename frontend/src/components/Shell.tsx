import type { Course, NewCourse } from '../api';
import { SECTIONS, type Place } from '../lib/nav';
import { ArchivedCourses, CourseTree } from './CourseManager';

export function Sidebar({
  active,
  archived,
  at,
  onNavigate,
  onCreateCourse,
  onSetArchived,
}: {
  active: Course[];
  archived: Course[];
  at: Place;
  onNavigate: (to: Place) => void;
  onCreateCourse: (body: NewCourse) => Promise<void>;
  onSetArchived: (id: string, archived: boolean) => Promise<void>;
}) {
  return (
    <aside className="flex w-64 shrink-0 flex-col overflow-y-auto bg-[#f0f4f9] px-3 py-5">
      <div className="flex items-center gap-3 px-3 pb-6">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-lg shadow-sm">🎓</div>
        <div>
          <div className="font-semibold leading-tight text-slate-900">{import.meta.env.VITE_DISPLAY_NAME}</div>
          <div className="text-xs text-blue-700">LLM Wiki</div>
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

      <div className="flex items-center gap-3 border-t border-slate-200 px-3 pt-4">
        <img src={import.meta.env.VITE_AVATAR} alt="학습자" className="h-8 w-8 rounded-full object-cover" />
        <div className="min-w-0 flex-1 text-sm font-medium text-slate-800">학습자</div>
      </div>
    </aside>
  );
}

export function TopBar({ courseTitle, at }: { courseTitle: string; at: Place }) {
  const section = SECTIONS.find((s) => s.key === at.section)!;
  return (
    <header className="flex h-16 shrink-0 items-center border-b border-slate-100 px-6">
      <nav aria-label="현재 위치">
        <ol className="flex min-w-0 items-center gap-2 text-sm">
          <li className="min-w-0 truncate font-semibold text-slate-900">{courseTitle}</li>
          <li aria-hidden className="text-slate-300">
            ›
          </li>
          <li aria-current="page" className="shrink-0 text-slate-600">
            {section.label}
          </li>
        </ol>
      </nav>
    </header>
  );
}

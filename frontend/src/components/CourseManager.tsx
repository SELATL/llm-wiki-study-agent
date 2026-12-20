import { useState, type DragEvent } from 'react';
import type { Course, NewCourse } from '../api';
import { useFolders } from '../lib/folders';
import { SECTIONS, type Place } from '../lib/nav';
import { useRequest } from '../lib/useRequest';
import { CourseCreateModal, GuideModal } from './CourseGuide';
import { ErrorNotice } from './ui';

const SMALL_BUTTON =
  'shrink-0 rounded-full px-1.5 py-1 text-xs text-slate-500 transition hover:bg-slate-200/80 hover:text-slate-800 disabled:cursor-not-allowed disabled:opacity-50';

type CourseDialog = { kind: 'create' } | { kind: 'guide'; course: Course } | null;

const COURSE_MIME = 'application/x-study-course';
const UNFILED = 'unfiled';
const NEW_FOLDER = 'new';
const DROP_HIGHLIGHT = 'bg-blue-50 ring-1 ring-blue-300';
const ICON_BUTTON =
  'flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-slate-500 transition hover:bg-slate-200/80 hover:text-slate-800';

function Icon({ d }: { d: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className="h-4 w-4">
      <path d={d} />
    </svg>
  );
}
const FOLDER = 'M3 7.5A1.5 1.5 0 0 1 4.5 6h4.38l2 2h8.62A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z';
const FOLDER_PLUS = `${FOLDER}M12 11v5M9.5 13.5h5`;
const PENCIL = 'M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4';
const TRASH = 'M4 7h16M10 11v6M14 11v6M6 7l1 12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-12M9 7V4h6v3';

function NameInput({ initial, label, onDone }: { initial: string; label: string; onDone: (name: string | null) => void }) {
  const finish = (value: string | null) => onDone(value === null || value.trim() === '' ? null : value.trim());
  return (
    <input
      autoFocus
      defaultValue={initial}
      maxLength={40}
      aria-label={label}
      placeholder="예: 26-동계 계절학기"
      onFocus={(e) => e.currentTarget.select()}
      onBlur={(e) => finish(e.currentTarget.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') finish(e.currentTarget.value);
        if (e.key === 'Escape') finish(null);
      }}
      className="min-w-0 flex-1 rounded-full border border-blue-300 bg-white px-3 py-1.5 text-sm text-slate-900 outline-none focus:ring-2 focus:ring-blue-200"
    />
  );
}

export function CourseTree({
  courses,
  at,
  onNavigate,
  onCreate,
  onArchive,
}: {
  courses: Course[];
  at: Place;
  onNavigate: (to: Place) => void;
  onCreate: (body: NewCourse) => Promise<void>;
  onArchive: (id: string) => Promise<void>;
}) {
  const { pending, error, run } = useRequest();
  const [dialog, setDialog] = useState<CourseDialog>(null);
  const closeDialog = () => setDialog(null);
  // Only the current course can be open; this remembers that the user folded it.
  const [folded, setFolded] = useState<string | null>(null);
  const folders = useFolders();
  // Folder id being named, or NEW_FOLDER while a folder is being created.
  const [naming, setNaming] = useState<string | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  // The drop target under the pointer: a folder id, or UNFILED.
  const [over, setOver] = useState<string | null>(null);

  const dropTarget = (folder: string | null) => {
    const key = folder ?? UNFILED;
    return {
      onDragOver: (e: DragEvent) => {
        if (!e.dataTransfer.types.includes(COURSE_MIME)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
        if (over !== key) setOver(key);
      },
      onDragLeave: (e: DragEvent) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver((o) => (o === key ? null : o));
      },
      onDrop: (e: DragEvent) => {
        const course = e.dataTransfer.getData(COURSE_MIME);
        if (!course) return;
        e.preventDefault();
        folders.move(course, folder);
        setOver(null);
        setDragging(null);
      },
    };
  };
  const highlight = (folder: string | null) => (dragging !== null && over === (folder ?? UNFILED) ? DROP_HIGHLIGHT : '');

  const renderCourse = (c: Course) => {
    const current = c.id === at.course;
    const open = current && folded !== c.id;
    const menuId = `course-menu-${c.id}`;
    return (
      <li key={c.id} className={dragging === c.id ? 'opacity-50' : undefined}>
        <div
          draggable
          onDragStart={(e) => {
            e.dataTransfer.setData(COURSE_MIME, c.id);
            e.dataTransfer.effectAllowed = 'move';
            setDragging(c.id);
          }}
          onDragEnd={() => {
            setDragging(null);
            setOver(null);
          }}
          className="flex items-center gap-0.5"
        >
          <button
            type="button"
            onClick={() => {
              if (current) {
                setFolded(open ? c.id : null);
              } else {
                setFolded(null);
                onNavigate({ course: c.id, section: at.section });
              }
            }}
            aria-expanded={open}
            aria-controls={open ? menuId : undefined}
            title={c.title}
            className={`flex min-w-0 flex-1 cursor-grab items-center gap-2 rounded-full px-3 py-2 text-left text-sm transition active:cursor-grabbing ${
              current ? 'bg-white font-semibold text-slate-900 shadow-sm' : 'text-slate-700 hover:bg-slate-200/60'
            }`}
          >
            <span
              aria-hidden
              className={`w-3 shrink-0 text-[10px] text-slate-400 transition-transform ${open ? 'rotate-90' : ''}`}
            >
              ▶
            </span>
            <span className="min-w-0 flex-1 truncate">{c.title}</span>
          </button>
          <button
            type="button"
            onClick={() => setDialog({ kind: 'guide', course: c })}
            aria-label={`${c.title} 가이드 편집`}
            title="출제·채점 가이드 편집"
            className={SMALL_BUTTON}
          >
            가이드
          </button>
          <button
            type="button"
            onClick={() => run(c.id, () => onArchive(c.id))}
            disabled={pending !== null}
            aria-label={`${c.title} 숨기기`}
            title="숨기기(보관)"
            className={SMALL_BUTTON}
          >
            {pending === c.id ? '…' : '숨기기'}
          </button>
        </div>
        {open ? (
          <ul id={menuId} aria-label={`${c.title} 메뉴`} className="mt-1 space-y-0.5 pl-6">
            {SECTIONS.map((s) => {
              const here = s.key === at.section;
              return (
                <li key={s.key}>
                  <button
                    type="button"
                    onClick={() => onNavigate({ course: c.id, section: s.key })}
                    aria-current={here ? 'page' : undefined}
                    className={`flex w-full items-center gap-2.5 rounded-full px-3 py-1.5 text-left text-sm transition ${
                      here ? 'bg-[#d3e3fd] font-semibold text-slate-900' : 'text-slate-600 hover:bg-slate-200/60'
                    }`}
                  >
                    <span
                      aria-hidden
                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${here ? 'bg-blue-600' : 'bg-slate-300'}`}
                    />
                    {s.label}
                  </button>
                </li>
              );
            })}
          </ul>
        ) : null}
      </li>
    );
  };

  const unfiled = courses.filter((c) => folders.folderOf(c.id) === null);

  return (
    <nav aria-labelledby="course-tree-heading">
      <div {...dropTarget(null)} className={`flex items-center justify-between rounded-full pb-1 pl-3 pr-1 transition ${highlight(null)}`}>
        <h2 id="course-tree-heading" className="py-1 text-xs font-medium text-slate-500">
          내 과목
        </h2>
        <button
          type="button"
          onClick={() => setNaming(NEW_FOLDER)}
          aria-label="학기 폴더 추가"
          title="학기 폴더 추가"
          className={ICON_BUTTON}
        >
          <Icon d={FOLDER_PLUS} />
        </button>
      </div>

      {naming === NEW_FOLDER ? (
        <div className="flex px-1 pb-1">
          <NameInput
            initial=""
            label="새 학기 폴더 이름"
            onDone={(name) => {
              if (name !== null) folders.create(name);
              setNaming(null);
            }}
          />
        </div>
      ) : null}

      {folders.folders.length > 0 ? (
        <ul className="space-y-1 pb-1">
          {folders.folders.map((f) => {
            const inside = courses.filter((c) => folders.folderOf(c.id) === f.id);
            const bodyId = `folder-${f.id}`;
            const holdsCurrent = inside.some((c) => c.id === at.course);
            return (
              <li key={f.id} {...dropTarget(f.id)} className={`rounded-2xl transition ${highlight(f.id)}`}>
                <div className="group flex items-center gap-0.5">
                  {naming === f.id ? (
                    <NameInput
                      initial={f.name}
                      label="학기 폴더 이름 변경"
                      onDone={(name) => {
                        if (name !== null) folders.rename(f.id, name);
                        setNaming(null);
                      }}
                    />
                  ) : (
                    <button
                      type="button"
                      onClick={() => folders.toggle(f.id)}
                      aria-expanded={!f.collapsed}
                      aria-controls={f.collapsed ? undefined : bodyId}
                      title={f.name}
                      className={`flex min-w-0 flex-1 items-center gap-2 rounded-full px-3 py-2 text-left text-sm text-slate-700 transition hover:bg-slate-200/60 ${
                        f.collapsed && holdsCurrent ? 'font-semibold text-slate-900' : ''
                      }`}
                    >
                      <span
                        aria-hidden
                        className={`w-3 shrink-0 text-[10px] text-slate-400 transition-transform ${f.collapsed ? '' : 'rotate-90'}`}
                      >
                        ▶
                      </span>
                      <span className="shrink-0 text-slate-500">
                        <Icon d={FOLDER} />
                      </span>
                      <span className="min-w-0 flex-1 truncate">{f.name}</span>
                      <span className="shrink-0 text-xs text-slate-400">{inside.length}</span>
                    </button>
                  )}
                  {naming === f.id ? null : (
                    <span className="flex opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
                      <button type="button" onClick={() => setNaming(f.id)} aria-label={`${f.name} 이름 변경`} title="이름 변경" className={ICON_BUTTON}>
                        <Icon d={PENCIL} />
                      </button>
                      <button
                        type="button"
                        onClick={() => folders.remove(f.id)}
                        aria-label={`${f.name} 폴더 삭제`}
                        title="폴더 삭제 (과목은 미분류로 이동)"
                        className={ICON_BUTTON}
                      >
                        <Icon d={TRASH} />
                      </button>
                    </span>
                  )}
                </div>
                {f.collapsed ? null : (
                  <ul id={bodyId} aria-label={`${f.name} 과목`} className="space-y-1 pb-1 pl-4">
                    {inside.length > 0 ? (
                      inside.map(renderCourse)
                    ) : (
                      <li className="px-3 py-1.5 text-xs text-slate-400">과목을 끌어다 놓으세요</li>
                    )}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      ) : null}

      <div {...dropTarget(null)} className={`rounded-2xl transition ${highlight(null)}`}>
        {folders.folders.length > 0 && (unfiled.length > 0 || dragging !== null) ? (
          <div className="px-3 pb-1 pt-2 text-xs text-slate-400">미분류</div>
        ) : null}
        <ul className="space-y-1">{unfiled.map(renderCourse)}</ul>
        {dragging !== null && unfiled.length === 0 ? (
          <div className="mx-1 rounded-full border border-dashed border-slate-300 px-3 py-2 text-xs text-slate-400">
            여기로 끌어 폴더에서 꺼내기
          </div>
        ) : null}
      </div>

      <button
        type="button"
        onClick={() => setDialog({ kind: 'create' })}
        className="mt-1 flex w-full items-center rounded-full px-4 py-2 text-left text-sm text-blue-700 transition hover:bg-slate-200/60"
      >
        + 새 과목 추가
      </button>

      {error ? <ErrorNotice info={error} className="mt-2" /> : null}

      {dialog?.kind === 'create' ? <CourseCreateModal onCreate={onCreate} onClose={closeDialog} /> : null}
      {dialog?.kind === 'guide' ? <GuideModal course={dialog.course} onClose={closeDialog} /> : null}
    </nav>
  );
}

export function ArchivedCourses({
  courses,
  onRestore,
}: {
  courses: Course[];
  onRestore: (id: string) => Promise<void>;
}) {
  const { pending, error, run } = useRequest();
  const [open, setOpen] = useState(false);
  if (courses.length === 0) return null;

  return (
    <div className="pb-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls="archived-courses"
        className="flex w-full items-center justify-between rounded-full px-3 py-2 text-left text-xs font-medium text-slate-500 transition hover:bg-slate-200/60"
      >
        <span>숨긴 과목 보기 ({courses.length})</span>
        <span aria-hidden>{open ? '▾' : '▸'}</span>
      </button>
      {open ? (
        <ul id="archived-courses" className="mt-1 space-y-1">
          {courses.map((c) => (
            <li key={c.id} className="flex items-center gap-1 pl-4">
              <span className="h-2 w-2 shrink-0 rounded-full bg-slate-300" />
              <span className="min-w-0 flex-1 truncate px-2 text-sm text-slate-500">{c.title}</span>
              <button
                type="button"
                onClick={() => run(c.id, () => onRestore(c.id))}
                disabled={pending !== null}
                aria-label={`${c.title} 복원`}
                className={SMALL_BUTTON}
              >
                {pending === c.id ? '…' : '복원'}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {error ? <ErrorNotice info={error} className="mt-2" /> : null}
    </div>
  );
}

import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  changeWeek,
  getPlanner,
  setPlannerWeeks,
  type Planner,
  type PlannerWeek,
  type Priority,
  type Recall,
  type WeekChange,
  type WeekStatus,
} from '../api';
import { ErrorNotice, Spinner } from '../components/ui';
import { STAGES } from '../lib/derive';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';

const MAX_WEEKS = 99;
const PAGE = 14;
const POLL_MS = 5_000;
const AUTOSAVE_MS = 800;

const LEVELS: { key: Priority; label: string }[] = [
  { key: 'high', label: '상' },
  { key: 'medium', label: '중' },
  { key: 'low', label: '하' },
];
const STATUSES: { key: WeekStatus; label: string; tone: string }[] = [
  { key: 'planned', label: '예정', tone: 'bg-slate-100 text-slate-700' },
  { key: 'in_progress', label: '진행중', tone: 'bg-blue-50 text-blue-800' },
  { key: 'done', label: '완료', tone: 'bg-emerald-100 text-emerald-800' },
];
const RECALL_STATE: Record<Recall['state'], string> = {
  scheduled: '예정',
  due: '곧 출제',
  making: '출제 중',
  ready: '시험지 보기',
  retrying: '출제 실패, 다시 시도 예정',
  failed: '출제 실패',
  no_lecture: '강의 자료를 올리면 출제',
  passed: '건너뜀',
};

const FIELD =
  'rounded-lg bg-white px-2.5 py-1.5 text-sm text-slate-900 outline-none ring-1 ring-slate-200 transition hover:ring-slate-300 focus:ring-2 focus:ring-blue-400';
const ARROW =
  'grid h-9 w-9 place-items-center rounded-full text-lg text-slate-700 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-30';

function WeeksForm({ initial, onSave, onCancel }: { initial: number | null; onSave: (weeks: number) => Promise<void>; onCancel?: () => void }) {
  const [value, setValue] = useState(initial ? String(initial) : '');
  const [busy, setBusy] = useState(false);
  const allowed = /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= MAX_WEEKS;
  const wrong = value !== '' && !allowed;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!allowed) return;
    setBusy(true);
    await onSave(Number(value));
    setBusy(false);
  }

  return (
    <form onSubmit={(e) => void submit(e)} noValidate className="rounded-3xl border border-slate-200 px-6 py-8 text-center">
      <label htmlFor="planner-weeks" className="text-lg font-semibold text-slate-900">
        몇 주차로 설정하시겠습니까?
      </label>
      <p className="mt-1 text-sm text-slate-500">1부터 {MAX_WEEKS}까지 입력할 수 있어요. 나중에 바꿔도 적어 둔 내용은 지워지지 않아요.</p>
      <div className="mt-5 flex items-center justify-center gap-2">
        <input
          id="planner-weeks"
          autoFocus
          inputMode="numeric"
          autoComplete="off"
          value={value}
          onChange={(e) => setValue(e.target.value.trim())}
          aria-invalid={wrong}
          aria-describedby="planner-weeks-error"
          placeholder="예: 15"
          className={`${FIELD} w-24 text-center text-base ${wrong ? 'ring-2 ring-rose-400 focus:ring-rose-400' : ''}`}
        />
        <span className="text-sm text-slate-700">주차</span>
        <button
          type="submit"
          disabled={!allowed || busy}
          className="ml-2 rounded-full bg-blue-600 px-5 py-2 text-sm font-medium text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          저장
        </button>
        {onCancel ? (
          <button type="button" onClick={onCancel} className="rounded-full px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
            취소
          </button>
        ) : null}
      </div>
      <p id="planner-weeks-error" role="alert" className="mt-3 min-h-5 text-sm font-medium text-rose-700">
        {wrong ? `입력할 수 없는 값이에요. 1부터 ${MAX_WEEKS}까지의 숫자만 입력해 주세요.` : ''}
      </p>
    </form>
  );
}

function shortDate(iso: string): string {
  const [, month, day] = iso.split('-');
  return `${Number(month)}/${Number(day)}`;
}

function Recalls({ recalls, onOpenExam }: { recalls: Recall[]; onOpenExam: (id: string) => void }) {
  return (
    <ul className="mt-1.5 space-y-0.5 text-xs text-slate-500">
      {recalls.map((r) => (
        <li key={r.stage}>
          {STAGES[r.stage]} 복습 {shortDate(r.due_on)} ·{' '}
          {r.exam_id ? (
            <button type="button" onClick={() => onOpenExam(r.exam_id!)} className="font-medium text-blue-700 underline-offset-2 hover:underline">
              {RECALL_STATE.ready}
            </button>
          ) : (
            <span className={r.state === 'failed' || r.state === 'retrying' || r.state === 'no_lecture' ? 'text-amber-800' : undefined}>
              {RECALL_STATE[r.state]}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

/**
 * A field that saves after a pause in typing, on Enter and when it loses focus. An empty or half-typed date
 * reads as '', so a date is cleared only on leaving the field.
 */
function SavedInput({ value, type, label, className, onSave }: { value: string; type: 'text' | 'date'; label: string; className: string; onSave: (value: string) => void }) {
  const [draft, setDraft] = useState(value);
  const input = useRef<HTMLInputElement>(null);
  const sent = useRef(value);

  // A value the server changed shows up, except over what is being typed.
  useEffect(() => {
    sent.current = value;
    if (document.activeElement !== input.current) setDraft(value);
  }, [value]);

  const save = () => {
    const next = draft.trim();
    if (next === sent.current || !input.current?.validity.valid) return;
    sent.current = next;
    onSave(next);
  };

  useEffect(() => {
    if (type === 'date' && !draft) return;
    const timer = window.setTimeout(save, AUTOSAVE_MS);
    return () => window.clearTimeout(timer);
  }, [draft]);

  return (
    <input
      ref={input}
      type={type}
      value={draft}
      aria-label={label}
      maxLength={type === 'text' ? 500 : undefined}
      min={type === 'date' ? '2000-01-01' : undefined}
      max={type === 'date' ? '2100-12-31' : undefined}
      placeholder={type === 'text' ? '배운 내용 (예: 반복문)' : undefined}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => {
        save();
        if (!input.current?.validity.valid) setDraft(value);
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && !e.nativeEvent.isComposing) e.currentTarget.blur();
      }}
      className={`${FIELD} ${className}`}
    />
  );
}

function WeekRow({ row, onChange, onOpenExam }: { row: PlannerWeek; onChange: (change: WeekChange) => void; onOpenExam: (id: string) => void }) {
  const status = STATUSES.find((s) => s.key === row.status)!;
  return (
    <tr className="border-t border-slate-100 align-top">
      <th scope="row" className="whitespace-nowrap bg-slate-50 px-4 py-4 text-left font-semibold text-slate-900">
        {row.week}주차
      </th>
      <td className="w-full px-3 py-3">
        <SavedInput type="text" value={row.progress} label={`${row.week}주차 진도`} className="w-full min-w-[12rem]" onSave={(progress) => onChange({ progress })} />
      </td>
      <td className="px-3 py-3">
        <select
          value={row.difficulty ?? ''}
          aria-label={`${row.week}주차 난이도`}
          onChange={(e) => onChange({ difficulty: (e.target.value || null) as Priority | null })}
          className={FIELD}
        >
          <option value="">선택</option>
          {LEVELS.map((l) => (
            <option key={l.key} value={l.key}>
              {l.label}
            </option>
          ))}
        </select>
      </td>
      <td className="px-3 py-3">
        <SavedInput type="date" value={row.studied_on ?? ''} label={`${row.week}주차 공부한 날짜`} className="" onSave={(date) => onChange({ studied_on: date || null })} />
      </td>
      <td className="whitespace-nowrap px-3 py-3">
        <select
          value={row.status}
          aria-label={`${row.week}주차 상태`}
          onChange={(e) => onChange({ status: e.target.value as WeekStatus })}
          className={`${FIELD} font-medium ${status.tone}`}
        >
          {STATUSES.map((s) => (
            <option key={s.key} value={s.key}>
              {s.label}
            </option>
          ))}
        </select>
        {row.recalls.length ? <Recalls recalls={row.recalls} onOpenExam={onOpenExam} /> : null}
      </td>
    </tr>
  );
}

export function PlannerPage({ course, recallVersion, onOpenExam }: { course: string; recallVersion: string; onOpenExam: (examId: string) => void }) {
  const [planner, setPlanner] = useState<Planner | null>(null);
  const [error, setError] = useState<ErrorInfo | null>(null);
  const [saving, setSaving] = useState(0);
  const [editing, setEditing] = useState(false);
  const [page, setPage] = useState(0);
  // Saves run one after another, and a read that started before a save must not undo it on screen.
  const queue = useRef<Promise<void>>(Promise.resolve());
  const saves = useRef(0);

  const pending = planner?.rows.some((r) => r.recalls.some((x) => x.state === 'due' || x.state === 'making')) ?? false;
  useEffect(() => {
    let alive = true;
    const load = () => {
      const before = saves.current;
      getPlanner(course).then(
        (p) => {
          if (alive && before === saves.current) setPlanner(p);
        },
        (e: unknown) => {
          if (alive) setError(toErrorInfo(e));
        },
      );
    };
    load();
    const timer = pending ? window.setInterval(load, POLL_MS) : undefined;
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [course, recallVersion, pending]);

  function save(send: () => Promise<Planner>): Promise<void> {
    saves.current += 1;
    setSaving((n) => n + 1);
    queue.current = queue.current.then(async () => {
      try {
        setPlanner(await send());
        setError(null);
      } catch (e) {
        setError(toErrorInfo(e));
      }
      saves.current += 1;
      setSaving((n) => n - 1);
    });
    return queue.current;
  }

  const saveWeeks = async (weeks: number) => {
    await save(() => setPlannerWeeks(course, weeks));
    setEditing(false);
    setPage((p) => Math.min(p, Math.ceil(weeks / PAGE) - 1));
  };

  const weeks = planner?.weeks ?? null;
  const pages = Math.ceil((weeks ?? 0) / PAGE);
  const rows = planner?.rows.slice(page * PAGE, (page + 1) * PAGE) ?? [];

  return (
    <div className="mx-auto max-w-5xl px-8 py-8">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900">플래너</h1>
          <p className="mt-2 text-sm text-slate-500">
            상태를 완료로 바꾸면 공부한 날짜로부터 3일, 7일, 1개월 뒤에 약점 위키로 복습 시험지를 만들어 드려요.
          </p>
        </div>
        {weeks ? (
          <div className="flex shrink-0 items-center gap-3 text-sm text-slate-500">
            <span role="status">{saving ? '저장 중…' : ''}</span>
            <button type="button" onClick={() => setEditing(!editing)} className="rounded-full bg-slate-100 px-4 py-2 font-medium text-slate-700 transition hover:bg-slate-200">
              총 {weeks}주차 변경
            </button>
          </div>
        ) : null}
      </div>

      {error ? <ErrorNotice info={error} className="mt-6" /> : null}
      {!planner && !error ? <Spinner className="mt-8" /> : null}

      {planner && (weeks === null || editing) ? (
        <div className="mt-8">
          <WeeksForm initial={weeks} onSave={saveWeeks} onCancel={weeks ? () => setEditing(false) : undefined} />
        </div>
      ) : null}

      {weeks ? (
        <>
          <div className="mt-6 overflow-x-auto rounded-3xl border border-slate-200">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  {['주차', '진도', '난이도', '공부한 날짜', '상태'].map((h) => (
                    <th key={h} scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <WeekRow key={r.week} row={r} onChange={(change) => void save(() => changeWeek(course, r.week, change))} onOpenExam={onOpenExam} />
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 ? (
            <nav aria-label="주차 페이지" className="mt-5 flex items-center justify-center gap-4">
              <button type="button" aria-label="이전 페이지" disabled={page === 0} onClick={() => setPage(page - 1)} className={ARROW}>
                ←
              </button>
              <span aria-live="polite" className="min-w-10 text-center text-sm font-semibold tabular-nums text-slate-900">
                -{page + 1}-
              </span>
              <button type="button" aria-label="다음 페이지" disabled={page >= pages - 1} onClick={() => setPage(page + 1)} className={ARROW}>
                →
              </button>
            </nav>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

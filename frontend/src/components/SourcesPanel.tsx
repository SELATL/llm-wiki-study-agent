import { useState, type DragEvent } from 'react';
import type { Source } from '../api';
import type { ErrorInfo } from '../lib/errors';
import { ErrorNotice, Spinner } from './ui';

export type UploadKind = Source['kind'];

/** Each upload kind's label, with the Korean particles that follow it. */
export const KINDS: Record<UploadKind, { label: string; none: string; into: string }> = {
  lecture: { label: '강의 자료', none: '아직 강의 자료가 없어요.', into: '강의 자료로' },
  submission: { label: '제출 답안', none: '아직 제출 답안이 없어요.', into: '제출 답안으로' },
};

/** A vault file with the name the panel shows for it. */
export interface SourceFile extends Source {
  name: string;
}

const pad = (n: number) => String(n).padStart(2, '0');

/**
 * Names each file by its uploaded name, else a name this browser remembered from an earlier upload,
 * else its kind, its place among files of that kind (oldest first, as listed) and its modification time.
 */
export function nameSources(sources: Source[], remembered: Readonly<Record<string, string>>): SourceFile[] {
  const seen: Record<UploadKind, number> = { lecture: 0, submission: 0 };
  return sources.map((s) => {
    const n = ++seen[s.kind];
    const at = new Date(s.modified_at);
    const fallback = `${KINDS[s.kind].label} ${n} · ${at.getMonth() + 1}월 ${at.getDate()}일 ${pad(at.getHours())}:${pad(at.getMinutes())}`;
    return { ...s, name: s.original_name ?? remembered[s.id] ?? fallback };
  });
}

/** Which file of a sequential multi-file upload is in flight. */
export interface UploadProgress {
  index: number;
  total: number;
  name: string;
}

function fileMeta(u: SourceFile): string {
  const ext = u.path.slice(u.path.lastIndexOf('.') + 1).toUpperCase();
  const size =
    u.size_bytes >= 1024 * 1024
      ? `${(u.size_bytes / (1024 * 1024)).toFixed(1)} MB`
      : `${Math.max(1, Math.round(u.size_bytes / 1024))} KB`;
  return `${ext} · ${size}`;
}

function FileIcon({ mediaType }: { mediaType: string }) {
  const tone = mediaType === 'application/pdf' ? 'text-rose-500' : mediaType.startsWith('image/') ? 'text-emerald-600' : 'text-blue-600';
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={`h-5 w-5 shrink-0 ${tone}`} fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" strokeLinejoin="round" />
      <path d="M14 3v5h5" strokeLinejoin="round" />
    </svg>
  );
}

export function SourcesPanel({
  tab,
  onTab,
  files,
  counts,
  checked,
  onCheck,
  onCheckAll,
  progress,
  loading,
  error,
  onPick,
  onDropFiles,
}: {
  tab: UploadKind;
  onTab: (k: UploadKind) => void;
  /** Vault files of the shown tab, newest first. */
  files: SourceFile[];
  counts: Record<UploadKind, number>;
  checked: ReadonlySet<string>;
  onCheck: (id: string, on: boolean) => void;
  onCheckAll: (on: boolean) => void;
  progress: UploadProgress | null;
  /** The file list is being fetched for the first time. */
  loading: boolean;
  error: ErrorInfo | null;
  onPick: () => void;
  onDropFiles: (files: File[]) => void;
}) {
  const [dragging, setDragging] = useState(false);
  const busy = progress !== null;
  const checkedHere = files.filter((u) => checked.has(u.id)).length;
  const all = files.length > 0 && checkedHere === files.length;

  // Only OS file drags count; other drags on the page pass through untouched.
  const hasFiles = (e: DragEvent) => e.dataTransfer.types.includes('Files');
  const onDragOver = (e: DragEvent<HTMLElement>) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = busy ? 'none' : 'copy';
    setDragging(true);
  };
  const onDragLeave = (e: DragEvent<HTMLElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
  };
  const onDrop = (e: DragEvent<HTMLElement>) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    setDragging(false);
    if (!busy && e.dataTransfer.files.length) onDropFiles(Array.from(e.dataTransfer.files));
  };

  return (
    <aside
      aria-labelledby="sources-heading"
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      className={`relative order-first flex flex-col border-b border-slate-100 px-4 py-5 transition-colors lg:order-none lg:min-h-0 lg:w-80 lg:shrink-0 lg:overflow-y-auto lg:border-b-0 lg:border-l ${
        dragging ? 'bg-blue-50 ring-2 ring-inset ring-blue-300' : 'bg-white'
      }`}
    >
      <div className="flex items-baseline justify-between px-1">
        <h2 id="sources-heading" className="text-base font-semibold text-slate-900">
          자료
        </h2>
        <span className="text-xs text-slate-400">파일 {counts.lecture + counts.submission}개</span>
      </div>

      <button
        type="button"
        onClick={onPick}
        disabled={busy}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-full bg-blue-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-blue-700 disabled:bg-blue-300"
      >
        <span aria-hidden className="text-lg leading-none">
          +
        </span>
        자료 추가
      </button>

      <div aria-label="자료 종류" className="mt-4 grid grid-cols-2 gap-1 rounded-full bg-[#f0f4f9] p-1 text-sm">
        {(Object.keys(KINDS) as UploadKind[]).map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => onTab(k)}
            aria-pressed={tab === k}
            className={`rounded-full px-3 py-1.5 transition ${
              tab === k ? 'bg-white font-semibold text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {KINDS[k].label} <span className="text-xs font-normal text-slate-400">{counts[k]}</span>
          </button>
        ))}
      </div>

      {progress ? (
        <div role="status" className="mt-3 flex items-center gap-2 rounded-xl bg-blue-50 px-3 py-2 text-xs text-blue-900">
          <Spinner className="h-3.5 w-3.5 border-blue-200 border-t-blue-600" />
          <span className="min-w-0 flex-1 truncate">
            업로드 중 {progress.index + 1}/{progress.total} · {progress.name}
          </span>
        </div>
      ) : null}
      {error ? <ErrorNotice info={error} className="mt-3 p-3 text-xs" /> : null}

      {files.length ? (
        <>
          <div className="mt-4 flex items-center justify-between border-b border-slate-100 px-2 pb-2 text-xs">
            <label className="flex cursor-pointer items-center gap-2 font-medium text-slate-600">
              <input
                type="checkbox"
                checked={all}
                ref={(el) => {
                  if (el) el.indeterminate = checkedHere > 0 && !all;
                }}
                onChange={() => onCheckAll(!all)}
                className="h-4 w-4 accent-blue-600"
              />
              전체 선택
            </label>
            <span aria-live="polite" className="text-slate-500">
              {checkedHere}개 선택
            </span>
          </div>
          <ul className="mt-1 space-y-0.5">
            {files.map((u) => (
              <li key={u.id}>
                <label
                  title={u.name}
                  className="flex cursor-pointer items-center gap-3 rounded-xl px-2 py-2 transition hover:bg-[#f0f4f9]"
                >
                  <FileIcon mediaType={u.media_type} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-slate-800">{u.name}</span>
                    <span className="block text-[11px] text-slate-400">{fileMeta(u)}</span>
                  </span>
                  <input
                    type="checkbox"
                    checked={checked.has(u.id)}
                    onChange={(e) => onCheck(u.id, e.target.checked)}
                    className="h-4 w-4 shrink-0 accent-blue-600"
                  />
                </label>
              </li>
            ))}
          </ul>
        </>
      ) : loading ? (
        <p role="status" className="mt-6 flex items-center justify-center gap-2 text-sm text-slate-400">
          <Spinner className="h-3.5 w-3.5" />
          자료를 불러오는 중…
        </p>
      ) : (
        <div className="mt-6 rounded-2xl border border-dashed border-slate-200 px-4 py-8 text-center text-sm text-slate-500">
          {KINDS[tab].none}
          <br />
          <span className="text-xs">+ 자료 추가를 누르거나 파일을 여기로 끌어 오세요.</span>
        </div>
      )}

      <p className="mt-auto px-1 pt-6 text-[11px] leading-5 text-slate-400">
        PDF · JPG · PNG · TXT · MD · 파일당 최대 20 MiB
        <br />
        이 패널에 파일을 끌어다 놓아도 {KINDS[tab].into} 올라가요.
      </p>

      {dragging ? (
        <div className="pointer-events-none absolute inset-3 flex items-center justify-center rounded-2xl border-2 border-dashed border-blue-400 bg-blue-50/90 text-sm font-medium text-blue-800">
          놓으면 {KINDS[tab].into} 올라가요
        </div>
      ) : null}
    </aside>
  );
}

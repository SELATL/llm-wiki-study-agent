import { useEffect, useId, useState, type FormEvent } from 'react';
import { getExamGuide, GUIDE_MAX, saveExamGuide, type Course, type NewCourse } from '../api';
import { toErrorInfo, type ErrorInfo } from '../lib/errors';
import { GUIDE_PRESETS, isReplaceable, presetOf, type GuidePreset } from '../lib/guidePresets';
import { useRequest } from '../lib/useRequest';
import { Modal } from './Modal';
import { ErrorNotice, Spinner } from './ui';

const INPUT =
  'w-full rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100';
const SECONDARY =
  'rounded-full px-4 py-2 text-sm text-slate-600 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50';
const PRIMARY =
  'rounded-full bg-blue-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50';
const DISCARD = '저장하지 않은 내용이 있습니다. 닫을까요?';

function GuideEditor({
  value,
  onChange,
  disabled = false,
}: {
  value: string;
  onChange: (text: string) => void;
  disabled?: boolean;
}) {
  const textareaId = useId();
  const counterId = useId();
  const current = presetOf(value);

  const choose = (p: GuidePreset) => {
    if (p.key === current) return;
    if (!isReplaceable(value) && !window.confirm(`작성한 내용을 '${p.label}' 템플릿으로 바꿀까요? 지금 내용은 사라집니다.`)) {
      return;
    }
    onChange(p.template);
  };

  return (
    <div className="mt-5 space-y-3">
      <fieldset>
        <legend className="text-xs font-medium text-slate-600">과목 유형 템플릿</legend>
        <div className="mt-1.5 flex flex-wrap gap-2">
          {GUIDE_PRESETS.map((p) => (
            <button
              key={p.key}
              type="button"
              onClick={() => choose(p)}
              disabled={disabled}
              aria-pressed={p.key === current}
              className={`rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition disabled:cursor-not-allowed disabled:opacity-50 ${
                p.key === current
                  ? 'bg-[#d3e3fd] text-slate-900 ring-blue-200'
                  : 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-50'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
      </fieldset>
      <div>
        <div className="flex items-baseline justify-between">
          <label htmlFor={textareaId} className="text-xs font-medium text-slate-600">
            출제·채점 가이드 <span className="font-mono font-normal text-slate-400">exam_guide.md</span>
          </label>
          <span id={counterId} className="text-xs tabular-nums text-slate-400">
            {value.length.toLocaleString()} / {GUIDE_MAX.toLocaleString()}
          </span>
        </div>
        <textarea
          id={textareaId}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          maxLength={GUIDE_MAX}
          rows={14}
          aria-describedby={counterId}
          placeholder="문항 스타일, 함정 포인트, 부분점수 기준을 적어 주세요."
          className="mt-1.5 w-full resize-y rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm leading-6 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50"
        />
        <p className="mt-1 text-xs leading-5 text-slate-400">
          시험 출제와 채점이 이 가이드를 따릅니다. 사실 근거는 업로드한 강의 자료에서만 가져옵니다.
        </p>
      </div>
    </div>
  );
}

export function CourseCreateModal({
  onCreate,
  onClose,
}: {
  onCreate: (body: NewCourse) => Promise<void>;
  onClose: () => void;
}) {
  const { pending, error, run } = useRequest();
  const [name, setName] = useState('');
  const [id, setId] = useState('');
  const [guide, setGuide] = useState('');
  const busy = pending !== null;
  const dirty = name.trim() !== '' || id.trim() !== '' || guide.trim() !== '';

  const close = () => {
    if (busy || (dirty && !window.confirm(DISCARD))) return;
    onClose();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body: NewCourse = { display_name: name.trim() };
    if (id.trim()) body.course_id = id.trim();
    if (guide.trim()) body.exam_guide = guide;
    if (await run('create', () => onCreate(body))) onClose();
  };

  return (
    <Modal title="새 과목 추가" onClose={close}>
      <form onSubmit={submit} className="mt-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-xs font-medium text-slate-600">
            과목명
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={120}
              autoFocus
              disabled={busy}
              placeholder="예: 자료구조"
              className={`${INPUT} mt-1`}
            />
          </label>
          <label className="block text-xs font-medium text-slate-600">
            과목 ID <span className="font-normal text-slate-400">(선택)</span>
            <input
              value={id}
              onChange={(e) => setId(e.target.value)}
              pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,47}"
              title="영문·숫자로 시작하고 영문·숫자·_·-만 쓸 수 있습니다 (최대 48자)."
              disabled={busy}
              placeholder="예: 02_Data_Structures"
              className={`${INPUT} mt-1 font-mono`}
            />
          </label>
        </div>
        <p className="mt-1 text-xs leading-5 text-slate-400">과목 ID는 영문·숫자·_·- 최대 48자. 비워 두면 과목명으로 자동 생성됩니다.</p>

        <GuideEditor value={guide} onChange={setGuide} disabled={busy} />

        {error ? <ErrorNotice info={error} className="mt-4" /> : null}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={close} disabled={busy} className={SECONDARY}>
            취소
          </button>
          <button type="submit" disabled={busy || !name.trim()} className={PRIMARY}>
            {busy ? '추가 중…' : '추가'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

type GuideLoad = { status: 'loading' } | { status: 'failed'; error: ErrorInfo } | { status: 'ready'; saved: string };

export function GuideModal({ course, onClose }: { course: Course; onClose: () => void }) {
  const { pending, error, run } = useRequest();
  const [load, setLoad] = useState<GuideLoad>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState('');
  const busy = pending !== null;
  const dirty = load.status === 'ready' && draft !== load.saved;

  useEffect(() => {
    let alive = true;
    getExamGuide(course.id).then(
      (content) => {
        if (!alive) return;
        setLoad({ status: 'ready', saved: content });
        setDraft(content);
      },
      (e: unknown) => {
        if (alive) setLoad({ status: 'failed', error: toErrorInfo(e) });
      },
    );
    return () => {
      alive = false;
    };
  }, [course.id, attempt]);

  const retry = () => {
    setLoad({ status: 'loading' });
    setAttempt((n) => n + 1);
  };

  const close = () => {
    if (busy || (dirty && !window.confirm(DISCARD))) return;
    onClose();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await run('save', async () => {
      await saveExamGuide(course.id, draft);
    })) onClose();
  };

  return (
    <Modal title={`${course.title} · 출제·채점 가이드`} onClose={close}>
      {load.status === 'loading' ? (
        <div className="mt-6 flex items-center gap-2 text-sm text-slate-500" role="status">
          <Spinner /> 가이드를 불러오는 중…
        </div>
      ) : null}

      {load.status === 'failed' ? (
        <div className="mt-4">
          <ErrorNotice info={load.error} />
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" onClick={onClose} className={SECONDARY}>
              닫기
            </button>
            <button type="button" onClick={retry} className={PRIMARY}>
              다시 시도
            </button>
          </div>
        </div>
      ) : null}

      {load.status === 'ready' ? (
        <form onSubmit={submit}>
          <GuideEditor value={draft} onChange={setDraft} disabled={busy} />
          {error ? <ErrorNotice info={error} className="mt-4" /> : null}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={close} disabled={busy} className={SECONDARY}>
              취소
            </button>
            <button type="submit" disabled={busy || !dirty} className={PRIMARY}>
              {busy ? '저장 중…' : '저장'}
            </button>
          </div>
        </form>
      ) : null}
    </Modal>
  );
}

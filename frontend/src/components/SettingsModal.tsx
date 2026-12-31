import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import {
  avatarSrc,
  updateAvatar,
  type AvatarProfile,
  initVault,
  saveSettings,
  testLlm,
  validateVault,
  type LlmTestResult,
  type Provider,
  type Settings,
  type VaultCheck,
  type VaultInit,
} from '../api';
import { messageFor, type ErrorInfo } from '../lib/errors';
import { draftFrom, keepsKey, llmOf, methodOf, patchFrom, pickMethod, pickProvider, type Draft, type Method } from '../lib/settings';
import { useRequest } from '../lib/useRequest';
import { Modal } from './Modal';
import { Badge, ErrorNotice, Spinner } from './ui';

const INPUT =
  'w-full rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50';
const SECONDARY =
  'rounded-full px-4 py-2 text-sm text-slate-600 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50';
const OUTLINE =
  'rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50';
const PRIMARY =
  'rounded-full bg-blue-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50';
const LABEL = 'block text-xs font-medium text-slate-600';
const HINT = 'mt-1 text-xs leading-5 text-slate-400';
const DISCARD = '저장하지 않은 설정이 있습니다. 닫을까요?';

const METHODS: { key: Method; label: string; blurb: string }[] = [
  { key: 'api', label: 'API 키', blurb: 'OpenAI나 Anthropic에서 발급한 키로 쓴 만큼 냅니다.' },
  { key: 'login', label: '구독 로그인', blurb: '구독 중인 Claude나 ChatGPT(Codex) 계정을 씁니다.' },
  { key: 'gateway', label: '학교 AI 게이트웨이', blurb: '학교나 기관이 준 주소로 연결합니다.' },
];

const PROVIDERS: { key: Provider; label: string }[] = [
  { key: 'openai', label: 'OpenAI' },
  { key: 'anthropic', label: 'Anthropic' },
];

const CLIS: Record<'claude_cli' | 'codex_cli', { label: string; command: string; login: string }> = {
  claude_cli: { label: 'Claude', command: 'claude', login: 'claude auth login' },
  codex_cli: { label: 'Codex', command: 'codex', login: 'codex login' },
};

const PILL = 'rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition disabled:cursor-not-allowed disabled:opacity-50';
const ON = 'bg-[#d3e3fd] text-slate-900 ring-blue-200';
const OFF = 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-50';

/** What answers now, in the words of the three methods. */
function activeLabel({ llm }: Settings): string {
  const { backend, direct } = llm;
  if (backend === 'claude_cli' || backend === 'codex_cli') return `구독 로그인 (${CLIS[backend].label})`;
  if (backend === 'direct') {
    return direct.provider === 'openai_compatible' ? '학교 AI 게이트웨이' : `API 키 (${PROVIDERS.find((p) => p.key === direct.provider)?.label})`;
  }
  return '직접 지정한 연결';
}

const MODEL_EXAMPLES: Record<Provider, string> = {
  openai: '예: gpt-4o-mini',
  anthropic: '예: claude-sonnet-5-6',
  openai_compatible: '예: 안내받은 모델 이름',
};

const VAULT_ERRORS: Record<string, string> = {
  not_absolute: '절대 경로를 입력해 주세요 (예: /Users/me/Documents/MyVault).',
  inside_runtime: '앱 내부 실행 폴더(.runtime) 안은 볼트로 쓸 수 없습니다.',
  symlink: '심볼릭 링크 경로는 쓸 수 없습니다. 실제 폴더 경로를 입력해 주세요.',
};

type Section = 'avatar' | 'llm' | 'vault' | 'save';

function SectionCard({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 p-4">
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      {note ? <div className="mt-0.5 text-xs leading-5 text-slate-500">{note}</div> : null}
      <div className="mt-3 space-y-3">{children}</div>
    </section>
  );
}

const sourceLabel = (source: 'user_config' | 'env') => (source === 'env' ? '서버 .env' : '대시보드 설정');

function Detected({ found }: { found: boolean }) {
  return found ? <Badge tone="emerald">설치됨</Badge> : <Badge tone="rose">설치되지 않음</Badge>;
}

function TestOutcome({ result }: { result: LlmTestResult }) {
  if (result.ok) {
    return (
      <p role="status" className="text-xs text-emerald-700">
        연결 성공 · {result.latency_ms.toLocaleString()} ms
      </p>
    );
  }
  return (
    <p role="alert" className="text-xs leading-5 text-rose-700">
      연결 실패 (<code className="font-mono">{result.error}</code>): {result.message || messageFor(result.error)}
    </p>
  );
}

function VaultBadges({ check }: { check: VaultCheck }) {
  const flags: [boolean, string, string, 'rose' | 'amber' | 'slate'][] = [
    [check.exists && check.is_dir, '폴더 존재', '폴더 없음', 'rose'],
    [check.writable, '쓰기 가능', '쓰기 불가', 'rose'],
    [check.obsidian, '옵시디언 볼트 감지', '옵시디언 폴더(.obsidian) 없음', 'slate'],
    [check.initialized, '초기화됨', '초기화 필요', 'amber'],
  ];
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1.5">
        {flags.map(([ok, yes, no, tone]) => (
          <Badge key={yes} tone={ok ? 'emerald' : tone}>
            {ok ? yes : no}
          </Badge>
        ))}
      </div>
      {check.error ? (
        <p role="alert" className="text-xs leading-5 text-rose-700">
          {VAULT_ERRORS[check.error] ?? '이 경로는 볼트로 쓸 수 없습니다.'} <code className="font-mono">{check.error}</code>
        </p>
      ) : null}
    </div>
  );
}

function InitOutcome({ result, active }: { result: VaultInit; active: boolean }) {
  return (
    <div role="status" className="rounded-2xl bg-slate-50 p-3 text-xs leading-5 text-slate-600">
      <div>
        새로 만듦:{' '}
        {result.created.length ? <span className="font-mono">{result.created.join(', ')}</span> : '없음 (이미 준비됨)'}
      </div>
      <div>
        기존 유지:{' '}
        {result.existing.length ? <span className="font-mono">{result.existing.join(', ')}</span> : '없음'}
      </div>
      {active ? null : <div className="font-medium text-blue-700">저장을 누르면 이 볼트로 전환됩니다.</div>}
      <div className="text-slate-400">과목별 폴더(01_Lectures … 05_Wiki, assets)는 과목을 추가할 때 만들어집니다.</div>
    </div>
  );
}

/** The form for loaded settings. Remount (key) it to start over from a fresh server copy. */
export function SettingsForm({
  saved,
  onSaved,
  onAvatar,
  onClose,
}: {
  saved: Settings;
  onSaved: (next: Settings) => void;
  onAvatar: (photo: AvatarProfile) => void;
  onClose: () => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<Draft>(() => draftFrom(saved));
  const { pending, error, run } = useRequest();
  const [errorAt, setErrorAt] = useState<Section | null>(null);
  // Each result is kept with the draft it describes, so an edit hides a stale answer.
  const [test, setTest] = useState<{ llm: string; result: LlmTestResult } | null>(null);
  const [check, setCheck] = useState<{ path: string; result: VaultCheck } | null>(null);
  const [init, setInit] = useState<{ path: string; result: VaultInit } | null>(null);

  const [justSaved, setJustSaved] = useState(false);
  const busy = pending !== null;
  const patch = patchFrom(saved, draft);
  const dirty = Object.keys(patch).length > 0;
  const llm = llmOf(draft);
  const vaultPath = draft.vaultPath.trim();
  const direct = saved.llm.direct;
  const method = methodOf(draft);
  const cli = draft.backend === 'claude_cli' || draft.backend === 'codex_cli' ? draft.backend : null;
  const storedKey = keepsKey(saved, draft);
  const otherKey = saved.llm.direct.has_api_key && !storedKey;

  const set = (change: Partial<Draft>) => {
    setDraft((d) => ({ ...d, ...change }));
    setJustSaved(false);
  };
  const act = (at: Section, key: string, fn: () => Promise<void>) => {
    setErrorAt(at);
    return run(key, fn);
  };
  const errorFor = (at: Section): ErrorInfo | null => (errorAt === at ? error : null);

  const close = () => {
    if (busy || (dirty && !window.confirm(DISCARD))) return;
    onClose();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!dirty) return;
    void act('save', 'save', async () => {
      const next = await saveSettings(patch);
      // Drops the typed key along with the rest of the draft.
      setDraft(draftFrom(next));
      setJustSaved(true);
      onSaved(next);
    });
  };

  // Avatar changes are independent of the unsaved form, including a typed API key.
  const changeAvatar = (file: File | null) =>
    act('avatar', 'avatar', async () => {
      setJustSaved(false);
      onAvatar(await updateAvatar(file));
    });

  const runTest = () =>
    llm &&
    act('llm', 'test', async () => {
      setTest(null);
      setTest({ llm: JSON.stringify(llm), result: await testLlm(llm) });
    });

  const runCheck = () =>
    act('vault', 'validate', async () => setCheck({ path: vaultPath, result: await validateVault(vaultPath) }));

  const runInit = (target: { path: string } | { use_workspace_default: true }, key: string) =>
    act('vault', key, async () => {
      const result = await initVault(target);
      set({ vaultPath: result.path });
      setInit({ path: result.path, result });
      setCheck({ path: result.path, result: result.validate });
    });

  const shownTest = test && test.llm === JSON.stringify(llm) ? test.result : null;
  const shownCheck = check && check.path === vaultPath ? check.result : null;
  const shownInit = init && init.path === vaultPath ? init.result : null;

  return (
    <form onSubmit={submit} autoComplete="off" className="mt-4 space-y-4">
      {saved.needs_setup ? (
        <p className="rounded-2xl bg-blue-50 p-3 text-sm leading-6 text-blue-900">
          처음 오셨군요. AI와 옵시디언 볼트를 연결하면 바로 시작할 수 있습니다. 연결 전에는 체험용 응답으로 동작합니다.
        </p>
      ) : null}
      {saved.config_error ? (
        <p role="alert" className="rounded-2xl bg-amber-50 p-3 text-sm leading-6 text-amber-900">
          저장된 설정 파일(.runtime/user_config.json)을 읽지 못해 서버 .env 설정으로 동작 중입니다. 저장하면 새로 기록합니다.
        </p>
      ) : null}

      <SectionCard title="프로필" note={`이름 설정: ${sourceLabel(saved.sources.branding)}`}>
        <div className="flex items-center gap-4">
          <img src={avatarSrc(saved)} alt="프로필 사진 미리보기"
            className="h-16 w-16 shrink-0 rounded-full bg-slate-100 object-cover ring-1 ring-slate-200" />
          <div>
            <input ref={picker} type="file" hidden accept="image/png,image/jpeg,image/webp"
              aria-label="프로필 사진 선택" disabled={busy}
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = '';
                if (file) void changeAvatar(file);
              }} />
            <div className="flex flex-wrap gap-2">
              <button type="button" className={OUTLINE} disabled={busy} onClick={() => picker.current?.click()}>사진 업로드</button>
              <button type="button" className={OUTLINE} disabled={busy || !saved.has_custom_avatar}
                onClick={() => void changeAvatar(null)}>기본으로 복원</button>
            </div>
            <p className={HINT} role="status">
              {pending === 'avatar' ? '사진을 변경하는 중…' : 'PNG, JPEG, WebP · 최대 2 MB · 사진은 즉시 적용됩니다.'}
            </p>
          </div>
        </div>
        {errorFor('avatar') ? <ErrorNotice info={errorFor('avatar')!} /> : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className={LABEL}>
            워크스페이스 이름
            <input
              value={draft.appName}
              onChange={(e) => set({ appName: e.target.value })}
              maxLength={80}
              disabled={busy}
              placeholder="예: Study Agent OS"
              className={`${INPUT} mt-1`}
            />
          </label>
          <label className={LABEL}>
            프로필 이름 (선택)
            <input
              value={draft.workspaceName}
              onChange={(e) => set({ workspaceName: e.target.value })}
              maxLength={80}
              disabled={busy}
              placeholder="예: 지우"
              className={`${INPUT} mt-1`}
            />
          </label>
        </div>
      </SectionCard>

      <SectionCard
        title="AI 연결"
        note={
          saved.llm.backend === 'fixture'
            ? '아직 연결된 AI가 없어 체험용 응답으로 동작 중입니다.'
            : `적용 중: ${activeLabel(saved)} · ${sourceLabel(saved.sources.llm)}`
        }
      >
        <fieldset>
          <legend className="sr-only">AI 연결 방법 선택</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {METHODS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => set(pickMethod(saved, draft, m.key))}
                disabled={busy}
                aria-pressed={method === m.key}
                className={`rounded-2xl p-3 text-left ring-1 ring-inset transition disabled:cursor-not-allowed disabled:opacity-50 ${method === m.key ? ON : OFF}`}
              >
                <span className="block text-sm font-semibold text-slate-900">{m.label}</span>
                <span className="mt-1 block text-xs leading-5 text-slate-600">{m.blurb}</span>
              </button>
            ))}
          </div>
        </fieldset>

        {method === null ? (
          <p className={HINT}>
            {saved.llm.backend === 'hermes'
              ? '서버 .env의 HERMES_CMD로 동작 중입니다. 위에서 방법을 고르고 저장하면 그 방법으로 바뀝니다.'
              : '세 가지 중 하나를 골라 주세요.'}
          </p>
        ) : null}

        {draft.backend === 'direct' ? (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              {method === 'gateway' ? (
                <label className={LABEL}>
                  게이트웨이 주소
                  <input
                    value={draft.baseUrl}
                    onChange={(e) => set({ baseUrl: e.target.value })}
                    disabled={busy}
                    inputMode="url"
                    placeholder="예: https://ai.example.ac.kr/v1"
                    className={`${INPUT} mt-1 font-mono`}
                  />
                </label>
              ) : (
                <label className={LABEL}>
                  서비스
                  <select
                    value={draft.provider}
                    onChange={(e) => set(pickProvider(saved, e.target.value as Provider))}
                    disabled={busy}
                    className={`${INPUT} mt-1`}
                  >
                    {PROVIDERS.map((p) => (
                      <option key={p.key} value={p.key}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className={LABEL}>
                모델명
                <input
                  value={draft.directModel}
                  onChange={(e) => set({ directModel: e.target.value })}
                  maxLength={128}
                  disabled={busy}
                  placeholder={MODEL_EXAMPLES[draft.provider]}
                  className={`${INPUT} mt-1 font-mono`}
                />
              </label>
            </div>
            {method === 'gateway' ? (
              <p className={HINT}>
                학교나 기관에서 안내받은 주소, 모델 이름, 키를 넣어 주세요. OpenAI 호환 방식이어야 하고 원격 주소는 https만 됩니다. 같은
                방식인 OpenRouter나 내 컴퓨터의 Ollama(<code className="font-mono">http://127.0.0.1:11434/v1</code>)도 연결됩니다.
              </p>
            ) : null}
            <div>
              <div className="flex items-center gap-2">
                <label htmlFor="settings-api-key" className={LABEL}>
                  API 키 {method === 'gateway' ? <span className="font-normal text-slate-400">(필요한 경우)</span> : null}
                </label>
                {storedKey && !draft.clearKey ? <Badge tone="emerald">설정됨</Badge> : null}
                {storedKey && !draft.clearKey && direct.api_key_masked ? (
                  <code className="font-mono text-xs text-slate-500">{direct.api_key_masked}</code>
                ) : null}
              </div>
              <div className="mt-1 flex items-center gap-2">
                <input
                  id="settings-api-key"
                  type="password"
                  value={draft.apiKey}
                  onChange={(e) => set({ apiKey: e.target.value, clearKey: false })}
                  autoComplete="off"
                  spellCheck={false}
                  disabled={busy}
                  placeholder={storedKey ? '비워 두면 저장된 키를 유지합니다' : 'sk-...'}
                  className={`${INPUT} font-mono`}
                />
                {storedKey ? (
                  <button
                    type="button"
                    onClick={() => set({ apiKey: '', clearKey: !draft.clearKey })}
                    disabled={busy}
                    aria-pressed={draft.clearKey}
                    className={`${OUTLINE} shrink-0`}
                  >
                    {draft.clearKey ? '삭제 취소' : '키 삭제'}
                  </button>
                ) : null}
              </div>
              <p className={HINT}>
                {draft.clearKey
                  ? '저장하면 저장된 API 키가 삭제됩니다.'
                  : otherKey
                    ? '저장된 키는 다른 서비스의 키라서 쓰지 않습니다. 저장하면 지워집니다.'
                    : '키는 이 컴퓨터의 .runtime/user_config.json에만 저장되며 화면에는 다시 표시되지 않습니다.'}
              </p>
            </div>
          </>
        ) : null}

        {cli ? (
          <>
            <fieldset>
              <legend className="sr-only">구독 계정 선택</legend>
              <div className="flex flex-wrap items-center gap-2">
                {(['claude_cli', 'codex_cli'] as const).map((key) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => set({ backend: key })}
                    disabled={busy}
                    aria-pressed={cli === key}
                    className={`${PILL} ${cli === key ? ON : OFF}`}
                  >
                    {CLIS[key].label}
                  </button>
                ))}
                <Detected found={cli === 'claude_cli' ? saved.detected.claude : saved.detected.codex} />
              </div>
            </fieldset>
            <p className="text-xs leading-5 text-slate-600">
              이 Mac의 <code className="font-mono">{CLIS[cli].command}</code> 프로그램에 로그인한 계정을 씁니다. 처음이라면 터미널에서{' '}
              <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">{CLIS[cli].login}</code>을 실행해 로그인한 뒤 연결 테스트를 눌러
              주세요. API 키는 필요 없습니다.
            </p>
            <label className={LABEL}>
              모델명 <span className="font-normal text-slate-400">(선택)</span>
              <input
                value={cli === 'claude_cli' ? draft.claudeModel : draft.codexModel}
                onChange={(e) => set(cli === 'claude_cli' ? { claudeModel: e.target.value } : { codexModel: e.target.value })}
                maxLength={128}
                disabled={busy}
                placeholder="비워 두면 기본 모델"
                className={`${INPUT} mt-1 font-mono`}
              />
            </label>
            <p className={HINT}>답변만 받으며 도구나 파일에는 접근하지 못하게 합니다. 이 방법은 이미지를 보내지 않아 시험지 그림의 자동 검수는 건너뜁니다.</p>
          </>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={runTest} disabled={busy || !llm} className={OUTLINE}>
            {pending === 'test' ? '연결 테스트 중…' : '연결 테스트'}
          </button>
          {pending === 'test' ? <Spinner /> : null}
          {shownTest ? <TestOutcome result={shownTest} /> : null}
        </div>
        {errorFor('llm') ? <ErrorNotice info={errorFor('llm')!} /> : null}
      </SectionCard>

      <SectionCard
        title="옵시디언 볼트 (LLM Wiki)"
        note={
          saved.vault.path
            ? `적용 중: ${saved.vault.path} · ${saved.vault.ready ? '준비됨' : '준비 안 됨'} · ${sourceLabel(saved.sources.vault)}`
            : '아직 연결된 볼트가 없습니다.'
        }
      >
        <label className={LABEL}>
          볼트 경로
          <input
            value={draft.vaultPath}
            onChange={(e) => set({ vaultPath: e.target.value })}
            disabled={busy}
            spellCheck={false}
            placeholder="예: /Users/me/Documents/MyVault"
            className={`${INPUT} mt-1 font-mono`}
          />
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={runCheck} disabled={busy || !vaultPath} className={OUTLINE}>
            {pending === 'validate' ? '확인 중…' : '경로 확인'}
          </button>
          <button type="button" onClick={() => runInit({ path: vaultPath }, 'init')} disabled={busy || !vaultPath} className={OUTLINE}>
            {pending === 'init' ? '초기화 중…' : 'Wiki 구조 초기화'}
          </button>
          <button
            type="button"
            onClick={() => runInit({ use_workspace_default: true }, 'workspace')}
            disabled={busy}
            className={OUTLINE}
          >
            {pending === 'workspace' ? '준비 중…' : '기본 체험 폴더 사용'}
          </button>
        </div>
        <p className={HINT}>
          옵시디언을 아직 쓰지 않는다면 기본 체험 폴더(<code className="font-mono">{saved.vault.workspace_default}</code>)를
          쓸 수 있습니다. 초기화는 없는 파일만 만들고 기존 파일은 덮어쓰지 않습니다.
        </p>
        {shownCheck ? <VaultBadges check={shownCheck} /> : null}
        {shownInit ? <InitOutcome result={shownInit} active={shownInit.path === saved.vault.path} /> : null}
        {errorFor('vault') ? <ErrorNotice info={errorFor('vault')!} /> : null}
      </SectionCard>

      {errorFor('save') ? <ErrorNotice info={errorFor('save')!} /> : null}
      <div className="flex items-center justify-end gap-2">
        {justSaved && !dirty ? (
          <span role="status" className="mr-auto text-xs text-emerald-700">
            저장했습니다.{saved.needs_setup ? ' 남은 항목을 마저 연결해 주세요.' : ''}
          </span>
        ) : null}
        <button type="button" onClick={close} disabled={busy} className={SECONDARY}>
          닫기
        </button>
        <button type="submit" disabled={busy || !dirty} className={PRIMARY}>
          {pending === 'save' ? '저장 중…' : '저장'}
        </button>
      </div>
    </form>
  );
}

export function SettingsModal({
  saved,
  loadError,
  onRetry,
  onSaved,
  onAvatar,
  onClose,
}: {
  saved: Settings | null;
  loadError: ErrorInfo | null;
  onRetry: () => void;
  onSaved: (next: Settings) => void;
  onAvatar: (photo: AvatarProfile) => void;
  onClose: () => void;
}) {
  return (
    <Modal title="⚙️ 설정" onClose={onClose}>
      {saved ? (
        <SettingsForm saved={saved} onSaved={onSaved} onAvatar={onAvatar} onClose={onClose} />
      ) : loadError ? (
        <div className="mt-4 space-y-4">
          <ErrorNotice info={loadError} />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className={SECONDARY}>
              닫기
            </button>
            <button type="button" onClick={onRetry} className={PRIMARY}>
              다시 시도
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex items-center gap-2 text-sm text-slate-500">
          <Spinner /> 설정을 불러오는 중…
        </div>
      )}
    </Modal>
  );
}

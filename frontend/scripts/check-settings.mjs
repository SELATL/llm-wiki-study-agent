import { build } from 'esbuild';
import { strict as assert } from 'node:assert';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';

const API = 'http://127.0.0.1:8000';
const FAKE_KEY = 'sk-test-0000000000001234';
const temp = mkdtempSync(resolve(tmpdir(), 'study-settings-ui-'));

// A fresh clone: nothing configured, the server runs on fixture.
const fresh = () => ({
  avatar_url: '/avatar.svg', has_custom_avatar: false,
  needs_setup: true,
  config_error: false,
  sources: { llm: 'env', vault: 'env', branding: 'env' },
  branding: { app_name: 'Study Agent OS', workspace_name: null },
  llm: {
    backend: 'fixture',
    direct: { provider: 'openai', base_url: null, model: null, has_api_key: false, api_key_masked: null },
    claude_cli: { model: null },
    codex_cli: { model: null },
  },
  detected: { claude: false, codex: true, hermes: false },
  vault: { path: null, ready: false, workspace_default: '/abs/project/workspace_vault' },
});

// The owner's setup: Hermes and the vault from .env, no user_config.json.
const owner = () => {
  const s = fresh();
  s.needs_setup = false;
  s.llm.backend = 'hermes';
  s.detected.hermes = true;
  s.vault = { ...s.vault, path: '/abs/vault', ready: true };
  return s;
};

const withDirect = (direct) => {
  const s = owner();
  s.sources.llm = 'user_config';
  s.llm.backend = 'direct';
  s.llm.direct = { ...s.llm.direct, ...direct };
  return s;
};

const pressed = (html) => [...html.matchAll(/aria-pressed="true"[^>]*>(?:<span[^>]*>)?([^<]*)</g)].map((m) => m[1]);
const button = (html, label) => {
  const m = html.match(new RegExp(`<button[^>]*>${label}</button>`));
  assert.ok(m, `button ${label} rendered`);
  return m[0];
};
const disabled = (html, label) => button(html, label).includes('disabled=""');

try {
  const outfile = resolve(temp, 'settings.cjs');
  await build({
    stdin: {
      contents: `import React from 'react'; import { renderToStaticMarkup } from 'react-dom/server';
import { SettingsForm, SettingsModal } from './src/components/SettingsModal';
export * from './src/lib/settings';
export * from './src/api';
export { toErrorInfo } from './src/lib/errors';
const noop = () => {};
export const form = (saved) => renderToStaticMarkup(<SettingsForm saved={saved} onSaved={noop} onClose={noop}/>);
export const modal = (props) => renderToStaticMarkup(<SettingsModal saved={null} loadError={null} onRetry={noop} onSaved={noop} onClose={noop} {...props}/>);`,
      resolveDir: process.cwd(),
      loader: 'tsx',
    },
    bundle: true,
    platform: 'node',
    format: 'cjs',
    outfile,
    jsx: 'automatic',
    define: {
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(API),
      'import.meta.env.VITE_DISPLAY_NAME': '"Build Name"',
    },
  });
  const ui = createRequire(import.meta.url)(outfile);

  // Rendering: fresh clone.
  let html = ui.form(fresh());
  assert.match(html, /처음 오셨군요/);
  assert.match(html, /체험용 응답으로 동작 중/);
  assert.deepEqual(pressed(html), [], 'no method preselected on fixture');
  assert.ok(disabled(html, '연결 테스트'), 'test needs a chosen method');
  assert.ok(disabled(html, '저장'), 'nothing to save yet');
  assert.ok(!disabled(html, '기본 체험 폴더 사용'));
  assert.ok(disabled(html, '경로 확인'), 'path check needs a path');
  assert.match(html, /\/abs\/project\/workspace_vault/);
  for (const label of ['API 키', '구독 로그인', '학교 AI 게이트웨이', '프로필', '워크스페이스 이름', '프로필 이름 \\(선택\\)', '사진 업로드', '기본으로 복원', '옵시디언 볼트 \\(LLM Wiki\\)']) {
    assert.match(html, new RegExp(label));
  }

  assert.equal([...html.matchAll(/aria-pressed=/g)].length, 3, 'three ways to connect');
  assert.doesNotMatch(html, /Hermes/i);

  assert.match(html, /src="\/avatar.svg"/);
  assert.ok(disabled(html, '기본으로 복원'));
  const photo = { has_custom_avatar: true, avatar_url: '/api/settings/avatar?v=123' };
  const preview = ui.form({ ...owner(), ...photo });
  assert.ok(preview.includes(`src="${API}${photo.avatar_url}"`));
  assert.ok(!disabled(preview, '기본으로 복원'));
  assert.doesNotMatch(preview, /브랜딩|학교\/워크스페이스 이름/);

  // Rendering: the owner's .env setup is shown as is, without onboarding.
  html = ui.form(owner());
  assert.doesNotMatch(html, /처음 오셨군요/);
  assert.deepEqual(pressed(html), []);
  assert.match(html, /적용 중: 직접 지정한 연결 · 서버 \.env/);
  assert.match(html, /HERMES_CMD로 동작 중/);
  assert.match(html, /적용 중: \/abs\/vault · 준비됨/);
  assert.doesNotMatch(html, /type="password"/);

  // Rendering: a stored key shows only its mask, never fills the input.
  html = ui.form(withDirect({ has_api_key: true, api_key_masked: 'sk-...1234' }));
  assert.deepEqual(pressed(html), ['API 키']);
  assert.match(html, /적용 중: API 키 \(OpenAI\)/);
  assert.match(html, /설정됨/);
  assert.match(html, /sk-\.\.\.1234/);
  assert.match(html, /<input id="settings-api-key" type="password" autoComplete="off"[^>]*value=""/);
  assert.match(html, /비워 두면 저장된 키를 유지합니다/);
  assert.ok(button(html, '키 삭제'));
  assert.doesNotMatch(html, /게이트웨이 주소/, 'address only for a gateway');
  assert.doesNotMatch(html, /<option[^>]*>[^<]*호환/);

  html = ui.form(withDirect({ provider: 'openai_compatible', base_url: 'http://127.0.0.1:11434/v1' }));
  assert.deepEqual(pressed(html), ['학교 AI 게이트웨이']);
  assert.match(html, /게이트웨이 주소<input/);
  assert.match(html, /placeholder="예: https:\/\/ai\.example\.ac\.kr\/v1"/);
  assert.match(html, /OpenRouter/);
  assert.doesNotMatch(html, /키 삭제/, 'no delete without a stored key');

  // Rendering: CLI detection badges.
  const cli = (backend) => {
    const s = owner();
    s.llm.backend = backend;
    return ui.form(s);
  };
  assert.deepEqual(pressed(cli('claude_cli')), ['구독 로그인', 'Claude']);
  assert.match(cli('claude_cli'), /설치되지 않음/);
  assert.match(cli('claude_cli'), /claude auth login/);
  assert.deepEqual(pressed(cli('codex_cli')), ['구독 로그인', 'Codex']);
  assert.match(cli('codex_cli'), />설치됨</);
  assert.match(cli('codex_cli'), /codex login/);

  const broken = owner();
  broken.config_error = true;
  assert.match(ui.form(broken), /user_config\.json\)을 읽지 못해/);

  // Rendering: load states of the modal.
  html = ui.modal({ loadError: ui.toErrorInfo(new ui.ApiError(503, 'service_unavailable', 'x')) });
  assert.match(html, /서비스를 일시적으로 사용할 수 없습니다/);
  assert.ok(button(html, '다시 시도'));
  assert.match(ui.modal({}), /설정을 불러오는 중/);

  // Draft → request bodies.
  const base = owner();
  const draft = (s, change) => ({ ...ui.draftFrom(s), ...change });
  assert.deepEqual(ui.patchFrom(base, ui.draftFrom(base)), {}, 'unchanged draft saves nothing');
  assert.deepEqual(ui.patchFrom(base, draft(base, { appName: '  My App ' })), {
    branding: { app_name: 'My App', workspace_name: null },
  });
  assert.deepEqual(ui.patchFrom(base, draft(base, { vaultPath: '/abs/other ' })), { vault_path: '/abs/other' });
  assert.deepEqual(ui.patchFrom(fresh(), ui.draftFrom(fresh())), {}, 'no backend chosen sends no llm');
  const typed = ui.patchFrom(base, draft(base, { backend: 'direct', apiKey: FAKE_KEY, directModel: 'gpt-4o-mini' }));
  assert.deepEqual(typed.llm.direct, { provider: 'openai', base_url: null, model: 'gpt-4o-mini', api_key: FAKE_KEY });
  const stored = withDirect({ has_api_key: true, api_key_masked: 'sk-...1234' });
  assert.ok(!('api_key' in ui.llmOf(ui.draftFrom(stored)).direct), 'empty key field keeps the stored key');
  assert.equal(ui.patchFrom(stored, draft(stored, { clearKey: true })).llm.direct.api_key, '', 'delete sends ""');

  // Switching methods: a key and model stay with the service they were entered for.
  const keyed = withDirect({ has_api_key: true, api_key_masked: 'sk-...1234', model: 'gpt-4o-mini' });
  const pick = (d, method) => ({ ...d, ...ui.pickMethod(keyed, d, method) });
  const start = ui.draftFrom(keyed);
  const gateway = pick({ ...start, apiKey: FAKE_KEY }, 'gateway');
  assert.deepEqual([ui.methodOf(gateway), gateway.provider, gateway.directModel, gateway.apiKey], ['gateway', 'openai_compatible', '', '']);
  assert.ok(ui.keepsKey(keyed, start) && !ui.keepsKey(keyed, gateway));
  assert.deepEqual(pick(gateway, 'api'), start, 'going back restores what is saved');
  assert.deepEqual(pick(gateway, 'login'), { ...start, backend: 'codex_cli' }, 'login leaves the saved service alone and picks the installed CLI');
  assert.equal(ui.draftFrom(owner()).backend, null, 'a command from .env is none of the three');
  assert.deepEqual(ui.patchFrom(owner(), draft(owner(), { appName: 'X' })).llm, undefined, 'and saving a name does not replace it');

  // Profile names do not replace the workspace name.
  assert.equal(ui.displayName(null), 'Build Name');
  assert.equal(ui.displayName(owner()), 'Study Agent OS');
  const branded = owner();
  branded.sources.branding = 'user_config';
  branded.branding = { app_name: 'My App', workspace_name: null };
  assert.equal(ui.displayName(branded), 'My App');
  branded.branding.workspace_name = 'My School';
  assert.equal(ui.displayName(branded), 'My App');
  assert.ok(ui.changesData(fresh(), owner()));
  assert.ok(!ui.changesData(owner(), branded), 'branding alone does not reload pages');

  // API client against a stubbed fetch.
  const calls = [];
  const logged = [];
  let reply = () => new Response('{}', { status: 200 });
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method ?? 'GET', body: init.body instanceof FormData ? init.body : init.body ? JSON.parse(init.body) : null });
    return reply();
  };
  for (const level of ['log', 'info', 'warn', 'error', 'debug']) {
    const original = console[level];
    console[level] = (...args) => {
      logged.push(args.map(String).join(' '));
      original(...args);
    };
  }
  const json = (status, body) => () => new Response(JSON.stringify(body), { status });

  reply = json(200, fresh());
  assert.equal((await ui.getSettings()).needs_setup, true);
  assert.deepEqual(calls.at(-1), { url: `${API}/api/settings`, method: 'GET', body: null });

  reply = json(200, owner());
  await ui.saveSettings(typed);
  assert.equal(calls.at(-1).method, 'PUT');
  assert.equal(calls.at(-1).url, `${API}/api/settings`);
  assert.equal(calls.at(-1).body.llm.direct.api_key, FAKE_KEY);

  const failing = async (status, code) => {
    reply = json(status, { error: { code, message: 'server text' } });
    return ui.saveSettings({ vault_path: '/abs/x' }).then(
      () => assert.fail(`${code} should reject`),
      (e) => ui.toErrorInfo(e),
    );
  };
  assert.match((await failing(409, 'settings_busy')).message, /실행 중인 작업이 있어/);
  assert.match((await failing(422, 'vault_not_initialized')).message, /Wiki 구조 초기화/);
  assert.match((await failing(422, 'vault_invalid')).message, /볼트 경로를 쓸 수 없습니다/);

  reply = json(200, { ok: false, backend: 'direct', error: 'model_unavailable', message: '할당량' });
  await ui.testLlm(ui.llmOf(ui.draftFrom(stored)));
  assert.equal(calls.at(-1).url, `${API}/api/settings/test-llm`);
  assert.equal(calls.at(-1).body.llm.backend, 'direct');
  assert.ok(!('api_key' in calls.at(-1).body.llm.direct), 'test omits an empty key');

  reply = json(200, { path: '/abs/x', exists: true, is_dir: true, writable: true, obsidian: true, initialized: false, error: null });
  await ui.validateVault('/abs/x');
  assert.deepEqual(calls.at(-1).body, { path: '/abs/x' });
  reply = json(200, { path: '/abs/project/workspace_vault', created: [], existing: [], validate: {} });
  await ui.initVault({ use_workspace_default: true });
  assert.deepEqual(calls.at(-1), {
    url: `${API}/api/settings/vault/init`,
    method: 'POST',
    body: { use_workspace_default: true },
  });

  reply = json(200, photo);
  const file = new File(['pixels'], 'test.png', {type: 'image/png'});
  assert.deepEqual(await ui.updateAvatar(file), photo);
  assert.equal(calls.at(-1).method, 'POST');
  assert.equal(calls.at(-1).url, `${API}/api/settings/avatar`);
  assert.deepEqual([...calls.at(-1).body.keys()], ['file']);
  assert.equal(calls.at(-1).body.get('file').name, file.name);
  await assert.rejects(ui.updateAvatar(new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'big.png')), {code:'avatar_too_large'});
  reply = json(200, {avatar_url:'/avatar.svg', has_custom_avatar:false});
  assert.equal(ui.avatarSrc(await ui.updateAvatar(null)), '/avatar.svg');
  assert.deepEqual(calls.at(-1), {url:`${API}/api/settings/avatar`, method:'DELETE', body:null});

  globalThis.fetch = async () => {
    throw new TypeError('offline');
  };
  await ui.getSettings().then(
    () => assert.fail('offline should reject'),
    (e) => assert.equal(e.code, 'network_error'),
  );

  // The key never reaches a URL, a log line, or browser storage.
  assert.ok(calls.every((c) => !c.url.includes(FAKE_KEY)));
  assert.ok(logged.every((line) => !line.includes(FAKE_KEY)));
  for (const file of ['src/components/SettingsModal.tsx', 'src/lib/settings.ts']) {
    assert.doesNotMatch(readFileSync(file, 'utf8'), /localStorage|sessionStorage|console\./, file);
  }

  console.log('Settings UI: avatar upload/restore, onboarding, owner .env view, key masking, CLI badges, load states, request bodies, Korean errors passed.');
} finally {
  rmSync(temp, { recursive: true, force: true });
}

import type { LlmPatch, Provider, Settings, SettingsPatch } from '../api';

/** The three ways to connect an AI. A gateway is the direct backend with its own address. */
export type Method = 'api' | 'login' | 'gateway';

/** The settings form. The API key lives only here until it is sent. */
export interface Draft {
  appName: string;
  workspaceName: string;
  /** null while none of the three methods is chosen: the server runs on trial replies or on a command from its .env. */
  backend: 'direct' | 'claude_cli' | 'codex_cli' | null;
  provider: Provider;
  baseUrl: string;
  directModel: string;
  /** Typed key; '' keeps the stored one. */
  apiKey: string;
  /** The user asked to delete the stored key. */
  clearKey: boolean;
  claudeModel: string;
  codexModel: string;
  vaultPath: string;
}

export function draftFrom(s: Settings): Draft {
  return {
    appName: s.branding.app_name ?? '',
    workspaceName: s.branding.workspace_name ?? '',
    backend: s.llm.backend === 'fixture' || s.llm.backend === 'hermes' ? null : s.llm.backend,
    provider: s.llm.direct.provider,
    baseUrl: s.llm.direct.base_url ?? '',
    directModel: s.llm.direct.model ?? '',
    apiKey: '',
    clearKey: false,
    claudeModel: s.llm.claude_cli.model ?? '',
    codexModel: s.llm.codex_cli.model ?? '',
    vaultPath: s.vault.path ?? '',
  };
}

export function methodOf(d: Draft): Method | null {
  if (d.backend === null) return null;
  if (d.backend !== 'direct') return 'login';
  return d.provider === 'openai_compatible' ? 'gateway' : 'api';
}

/** Another service has its own models and key, so nothing typed or stored for the last one carries over. */
export function pickProvider(saved: Settings, provider: Provider): Partial<Draft> {
  const { direct } = saved.llm;
  return { provider, directModel: (provider === direct.provider && direct.model) || '', apiKey: '', clearKey: false };
}

export function pickMethod(saved: Settings, d: Draft, method: Method): Partial<Draft> {
  if (methodOf(d) === method) return {};
  if (method === 'login') {
    const stored = saved.llm.backend;
    const found = !saved.detected.claude && saved.detected.codex ? 'codex_cli' : 'claude_cli';
    // The other methods' fields go back to what is saved, so a key kept for later is not dropped.
    return {
      backend: stored === 'claude_cli' || stored === 'codex_cli' ? stored : found,
      baseUrl: saved.llm.direct.base_url ?? '',
      ...pickProvider(saved, saved.llm.direct.provider),
    };
  }
  const stored = saved.llm.direct.provider;
  const provider = method === 'gateway' ? 'openai_compatible' : stored === 'openai_compatible' ? 'openai' : stored;
  return { backend: 'direct', ...(provider === d.provider ? {} : pickProvider(saved, provider)) };
}

/** Whether the stored key belongs to the chosen service. The server drops it on a save for another one. */
export function keepsKey(saved: Settings, d: Draft): boolean {
  return saved.llm.direct.has_api_key && saved.llm.direct.provider === d.provider;
}

const text = (v: string) => v.trim() || null;

function brandingOf(d: Draft): Settings['branding'] {
  return { app_name: text(d.appName), workspace_name: text(d.workspaceName) };
}

/** The draft's LLM section, or null when no backend is chosen. The key is included only when typed or cleared. */
export function llmOf(d: Draft): LlmPatch | null {
  if (d.backend === null) return null;
  const key = d.apiKey.trim();
  return {
    backend: d.backend,
    direct: {
      provider: d.provider,
      base_url: text(d.baseUrl),
      model: text(d.directModel),
      ...(key ? { api_key: key } : d.clearKey ? { api_key: '' } : {}),
    },
    claude_cli: { model: text(d.claudeModel) },
    codex_cli: { model: text(d.codexModel) },
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Only the sections the user changed; an empty object means nothing to save. */
export function patchFrom(saved: Settings, d: Draft): SettingsPatch {
  const base = draftFrom(saved);
  const patch: SettingsPatch = {};
  if (!same(brandingOf(d), brandingOf(base))) patch.branding = brandingOf(d);
  const llm = llmOf(d);
  if (llm && !same(llm, llmOf(base))) patch.llm = llm;
  const vault = d.vaultPath.trim();
  if (vault && vault !== base.vaultPath) patch.vault_path = vault;
  return patch;
}

/** Keep the persisted keys: app_name labels the workspace, workspace_name labels its user. */
export function displayName(s: Settings | null): string {
  const fallback = import.meta.env.VITE_DISPLAY_NAME;
  return s?.branding.app_name || fallback;
}

/** Whether a save changed what the pages read (courses, models), so they should reload. */
export function changesData(before: Settings | null, after: Settings): boolean {
  return (
    !before ||
    before.needs_setup !== after.needs_setup ||
    before.vault.path !== after.vault.path ||
    before.llm.backend !== after.llm.backend
  );
}

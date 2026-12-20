import type { ChosenBackend, LlmPatch, Provider, Settings, SettingsPatch } from '../api';

/** The settings form. The API key lives only here until it is sent. */
export interface Draft {
  appName: string;
  workspaceName: string;
  /** null while the server runs on the fixture fallback and nothing is chosen yet. */
  backend: ChosenBackend | null;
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
    backend: s.llm.backend === 'fixture' ? null : s.llm.backend,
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

/** The name the shell shows. Branding from .env keeps the build-time name so the existing setup looks unchanged. */
export function displayName(s: Settings | null): string {
  const fallback = import.meta.env.VITE_DISPLAY_NAME;
  if (!s || s.sources.branding !== 'user_config') return fallback;
  return s.branding.workspace_name || s.branding.app_name || fallback;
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

import { RECORD_TYPE, type WikiIssue, type WikiSnapshot } from '../api';
import type { Tone } from '../components/ui';

export type KindKey = 'misconceptions' | 'recurring_mistakes' | 'unknowns';

export interface Kind {
  key: KindKey;
  label: string;
  tone: Tone;
  card: string;
  text: string;
}

export const KINDS: Kind[] = [
  { key: 'misconceptions', label: '오개념', tone: 'violet', card: 'bg-violet-50', text: 'text-violet-700' },
  { key: 'recurring_mistakes', label: '반복 오답', tone: 'amber', card: 'bg-amber-50', text: 'text-amber-800' },
  { key: 'unknowns', label: '이해 부족', tone: 'emerald', card: 'bg-emerald-50', text: 'text-emerald-700' },
];

export function kindOf(key: string): Kind | undefined {
  return KINDS.find((k) => k.key === key);
}

export interface WikiRow extends WikiIssue {
  kind: KindKey;
}

/** Live wiki rows of every kind, most-missed first. The wiki mixes record types (API_SPEC.md 파일과 위키). */
export function liveWikiRows(wiki: WikiSnapshot): WikiRow[] {
  return KINDS.flatMap((k) => (wiki[k.key] ?? []).map((issue) => ({ ...issue, kind: k.key })))
    .filter((r) => r.record_type === RECORD_TYPE)
    .sort(
      (a, b) =>
        b.count - a.count ||
        b.distinct_submission_count - a.distinct_submission_count ||
        a.issue_id.localeCompare(b.issue_id),
    );
}

import { RECORD_TYPE, type CourseExam, type Job, type RecallStage } from '../api';
import type { Tone } from '../components/ui';

/** A job the dashboard submitted, plus the Location header used to poll it. */
export interface Tracked {
  job: Job;
  location: string;
  /** The exam a grader job grades, so the exam page can show it in progress. */
  examId?: string;
}

/** A live exam with the title the dashboard shows. */
export interface Round {
  title: string;
  exam: CourseExam;
}

export const STAGES: Record<RecallStage, string> = { 3: '3일', 7: '7일', 30: '1개월' };

/** Numbers the exams the student asked for by creation order. Recall exams have their own title and take no number. */
export function liveRounds(exams: CourseExam[]): Round[] {
  let n = 0;
  return exams
    .filter((e) => e.record_type === RECORD_TYPE)
    .map((exam) => ({ title: exam.recall ? `<${STAGES[exam.recall.stage]} 액티브 리콜>` : roundLabel(++n), exam }));
}

/** The title, with the week that tells recall exams of the same stage apart. */
export function fullTitle({ title, exam }: Round): string {
  return exam.recall ? `${title} ${exam.recall.week}주차` : title;
}

export function roundLabel(n: number): string {
  return `${n}회차 시험지`;
}

export type RoundStatus = 'graded' | 'review' | 'ungraded';

export const ROUND_STATUS: Record<RoundStatus, { label: string; tone: Tone }> = {
  graded: { label: '채점 완료', tone: 'emerald' },
  review: { label: '검토 필요', tone: 'amber' },
  ungraded: { label: '미채점', tone: 'slate' },
};

export function roundStatus(exam: CourseExam): RoundStatus {
  if (exam.feedbacks.some((f) => f.status === 'graded')) return 'graded';
  return exam.feedbacks.length ? 'review' : 'ungraded';
}

const DATE_TIME = new Intl.DateTimeFormat('ko-KR', {
  month: 'long',
  day: 'numeric',
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});
const TIME = new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

/** `12월 19일 (토) 12:52` */
export function formatDateTime(iso: string): string {
  return DATE_TIME.format(new Date(iso));
}

export function formatTime(iso: string): string {
  return TIME.format(new Date(iso));
}

/** Drops the YAML frontmatter block so the preview shows only the body. */
export function stripFrontmatter(md: string): string {
  return md.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '');
}

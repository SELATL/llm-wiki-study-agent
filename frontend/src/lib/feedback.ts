import { parse } from 'yaml';

// Shapes from the YAML frontmatter the backend writes (ARCHITECTURE.md Feedback/Exam).
// The server sends these as Markdown with frontmatter, so parsing here keeps the
// scores, quotes and review flags that the rendered body would drop.

export interface AnswerRef {
  locator: string;
  quote: string;
}

export interface Award {
  criterion_id: string;
  awarded: number | null;
}

export interface FeedbackIssue {
  kind: string;
  issue_id: string;
  title: string;
}

export interface FeedbackItem {
  question_id: string;
  answer_refs: AnswerRef[];
  awards: Award[];
  comment: string;
  issues: FeedbackIssue[];
}

export interface Feedback {
  id: string;
  exam_id: string;
  submission_id: string;
  status: 'graded' | 'manual_review_required';
  items: FeedbackItem[];
  total_awarded: number | null;
  total_possible: number;
  misconception_tags: string[];
  review_reasons: string[];
}

export interface ExamCriterion {
  id: string;
  answer: string;
  points: number;
}

export interface ExamQuestion {
  id: string;
  prompt: string;
  criteria: ExamCriterion[];
  source_refs: AnswerRef[];
}

export interface Exam {
  id: string;
  questions: ExamQuestion[];
}

function frontmatter(md: string): Record<string, unknown> | null {
  const m = md.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!m) return null;
  try {
    const data: unknown = parse(m[1]);
    return data && typeof data === 'object' && !Array.isArray(data) ? (data as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

export function parseFeedback(md: string): Feedback | null {
  const d = frontmatter(md);
  if (!d || !Array.isArray(d.items)) return null;
  return {
    id: String(d.id ?? ''),
    exam_id: String(d.exam_id ?? ''),
    submission_id: String(d.submission_id ?? ''),
    status: d.status === 'manual_review_required' ? 'manual_review_required' : 'graded',
    items: d.items as FeedbackItem[],
    total_awarded: typeof d.total_awarded === 'number' ? d.total_awarded : null,
    total_possible: typeof d.total_possible === 'number' ? d.total_possible : 0,
    misconception_tags: Array.isArray(d.misconception_tags) ? (d.misconception_tags as string[]) : [],
    review_reasons: Array.isArray(d.review_reasons) ? (d.review_reasons as string[]) : [],
  };
}

export function parseExam(md: string): Exam | null {
  const d = frontmatter(md);
  if (!d || !Array.isArray(d.questions)) return null;
  return { id: String(d.id ?? ''), questions: d.questions as ExamQuestion[] };
}

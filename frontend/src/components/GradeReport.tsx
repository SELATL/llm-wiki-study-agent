import { Badge, GradingBadge } from './ui';
import type { Exam, ExamQuestion, Feedback, FeedbackItem } from '../lib/feedback';
import { kindOf } from '../lib/kinds';

/** Renders one parsed feedback: totals, manual-review state, and per-question awards with quotes. */
export function GradeReport({ feedback, exam }: { feedback: Feedback; exam: Exam | null }) {
  const questions = new Map<string, ExamQuestion>((exam?.questions ?? []).map((q) => [q.id, q]));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <GradingBadge status={feedback.status} />
        <div className="text-sm">
          <span className="text-xs text-slate-500">총점 </span>
          <span className="font-semibold tabular-nums">
            {feedback.total_awarded ?? '판독 불가'} / {feedback.total_possible}점
          </span>
        </div>
      </div>

      {feedback.status === 'manual_review_required' ? (
        <div role="note" className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
          <div className="flex items-center gap-2 font-semibold text-amber-900">
            <span aria-hidden>⚠︎</span> 수동 검토 필요
          </div>
          <p className="mt-1 text-sm leading-6 text-amber-900/80">
            채점 근거가 불확실하거나 답안 판독에 문제가 있어 점수를 확정하지 않았습니다. 아래 인용과 원본 답안을 직접
            확인해 주세요. 검토 전까지는 약점 위키에 반영되지 않습니다.
          </p>
          {feedback.review_reasons.length ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-900">
              {feedback.review_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <ul className="space-y-3">
        {feedback.items.map((item) => (
          <ItemCard key={item.question_id} item={item} question={questions.get(item.question_id)} />
        ))}
      </ul>
    </div>
  );
}

function ItemCard({ item, question }: { item: FeedbackItem; question: ExamQuestion | undefined }) {
  const possible = question ? question.criteria.reduce((s, c) => s + c.points, 0) : null;
  const sum = item.awards.reduce((s, a) => s + (a.awarded ?? 0), 0);
  const uncertain = item.awards.some((a) => a.awarded === null);

  return (
    <li className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-mono text-xs text-slate-400">{item.question_id}</div>
          {question ? <div className="mt-1 text-sm font-medium text-slate-900">{question.prompt}</div> : null}
        </div>
        <div className="shrink-0 text-right text-sm font-semibold tabular-nums">
          {uncertain ? <span className="text-amber-700">판독 불확실</span> : sum}
          {possible !== null ? ` / ${possible}점` : ''}
        </div>
      </div>

      {item.awards.length ? (
        <ul className="mt-3 divide-y divide-slate-100 text-sm">
          {item.awards.map((a) => {
            const c = question?.criteria.find((x) => x.id === a.criterion_id);
            return (
              <li key={a.criterion_id} className="flex items-center justify-between gap-3 py-1.5">
                <span className="min-w-0 truncate text-slate-700">
                  <span className="mr-2 font-mono text-xs text-slate-400">{a.criterion_id}</span>
                  {c?.answer ?? '루브릭 정보 없음'}
                </span>
                <span className="shrink-0 tabular-nums text-slate-800">
                  {a.awarded === null ? '확인 불가' : a.awarded}
                  {c ? ` / ${c.points}` : ''}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}

      {item.comment ? <p className="mt-3 text-sm leading-6 text-slate-700">{item.comment}</p> : null}

      {item.answer_refs.length ? (
        <div className="mt-3 space-y-2">
          {item.answer_refs.map((r, i) => (
            <blockquote key={i} className="border-l-4 border-slate-300 pl-3 text-sm text-slate-600">
              <span className="mr-2 font-mono text-[11px] text-slate-400">{r.locator}</span>
              “{r.quote}”
            </blockquote>
          ))}
        </div>
      ) : (
        <p className="mt-3 text-xs text-slate-400">답안 인용 없음 (무응답 또는 확인 불가)</p>
      )}

      {question && question.source_refs.length ? (
        <div className="mt-3 rounded-xl bg-slate-50 p-3 text-xs leading-5 text-slate-600">
          <div className="mb-1 font-medium text-slate-500">강의 근거</div>
          {question.source_refs.map((r, i) => (
            <div key={i}>
              <span className="mr-2 font-mono text-[11px] text-slate-400">{r.locator}</span>“{r.quote}”
            </div>
          ))}
        </div>
      ) : null}

      {item.issues.length ? (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {item.issues.map((i) => (
            <Badge key={`${i.kind}:${i.issue_id}`} tone={kindOf(i.kind)?.tone ?? 'amber'}>
              {i.title}
            </Badge>
          ))}
        </div>
      ) : null}
    </li>
  );
}

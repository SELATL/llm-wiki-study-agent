import { useEffect, useRef, useState } from 'react';
import type { RecallInbox } from '../api';
import { formatDateTime, STAGES } from '../lib/derive';

/** The student's avatar with a count of unread recall exams. A click opens them as chat messages. */
export function RecallInboxButton({
  avatar,
  inbox,
  onRead,
  onOpenExam,
}: {
  avatar: string;
  inbox: RecallInbox;
  onRead: (examIds: string[]) => void;
  onOpenExam: (course: string, examId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const unread = inbox.items.filter((i) => !i.read).map((i) => i.exam_id);

  // Whatever is on screen counts as read, also a message that arrives while the window is open.
  const unreadKey = unread.join(',');
  useEffect(() => {
    if (!open) return;
    if (unreadKey) onRead(unreadKey.split(','));
    list.current?.scrollTo(0, list.current.scrollHeight);
  }, [open, unreadKey]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="border-t border-slate-200 pt-3">
      {open ? (
        <div
          role="dialog"
          aria-label="복습 알림 채팅"
          className="fixed bottom-20 left-3 z-40 flex max-h-[min(32rem,calc(100vh-7rem))] w-80 flex-col overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-xl"
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">복습 알림</h2>
            <button type="button" onClick={() => setOpen(false)} aria-label="닫기" className="rounded-full px-2 py-1 text-sm text-slate-500 hover:bg-slate-100">
              ✕
            </button>
          </div>
          {inbox.items.length === 0 ? (
            <p className="px-5 py-8 text-center text-sm leading-6 text-slate-500">
              아직 알림이 없어요. 플래너에서 주차를 완료로 바꾸면 3일, 7일, 1개월 뒤에 복습 시험지를 알려 드려요.
            </p>
          ) : (
            <ol ref={list} className="space-y-4 overflow-y-auto bg-[#f0f4f9] px-4 py-4">
              {[...inbox.items].reverse().map((i) => (
                <li key={i.exam_id} className="flex items-start gap-2">
                  <span aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-white text-sm shadow-sm">
                    🎓
                  </span>
                  <div className="min-w-0">
                    <button
                      type="button"
                      onClick={() => {
                        setOpen(false);
                        onOpenExam(i.course, i.exam_id);
                      }}
                      className="break-words rounded-2xl rounded-tl-sm bg-white px-4 py-2.5 text-left text-sm text-slate-900 shadow-sm transition hover:bg-blue-50"
                    >
                      {i.course_title} {STAGES[i.stage]} 망각곡선 문제입니다!
                      <span className="mt-1 block text-xs font-medium text-blue-700">{i.week}주차 시험지 열기 →</span>
                    </button>
                    <div className="mt-1 pl-1 text-[11px] text-slate-500">{formatDateTime(i.created_at)}</div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-label={inbox.unread ? `학습자, 읽지 않은 알림 ${inbox.unread}개` : '학습자, 알림'}
        className="flex w-full items-center gap-3 rounded-full px-3 py-1.5 text-left transition hover:bg-slate-200/60"
      >
        <span className="relative shrink-0">
          <img src={avatar} alt="" className="h-8 w-8 rounded-full object-cover" />
          {inbox.unread ? (
            <span className="absolute -right-1.5 -top-1.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-red-600 px-1 text-[11px] font-bold leading-none text-white ring-2 ring-[#f0f4f9]">
              {inbox.unread > 99 ? '99+' : inbox.unread}
            </span>
          ) : null}
        </span>
        <span className="min-w-0 flex-1 text-sm font-medium text-slate-800">학습자</span>
      </button>
    </div>
  );
}

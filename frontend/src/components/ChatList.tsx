import type { Chat } from '../api';
import { formatDateTime } from '../lib/derive';
import type { ErrorInfo } from '../lib/errors';
import { SKILLS } from './JobCard';
import { ErrorNotice, Spinner } from './ui';

export function chatTitle(chat: Chat): string {
  return chat.title || SKILLS[chat.skill].label;
}

/** The study screen's side column: adding sources on top, then the course's chats. */
export function ChatList({
  chats,
  current,
  loading,
  error,
  disabled,
  onAddSources,
  onOpen,
  onNew,
  onDelete,
}: {
  chats: Chat[];
  /** The open chat, or null while a new one is being written. */
  current: string | null;
  loading: boolean;
  error: ErrorInfo | null;
  disabled: boolean;
  onAddSources: () => void;
  onOpen: (id: string) => void;
  onNew: () => void;
  onDelete: (chat: Chat) => void;
}) {
  return (
    <aside
      aria-labelledby="chats-heading"
      className="order-first flex flex-col border-b border-slate-100 bg-white px-4 py-5 lg:order-none lg:min-h-0 lg:w-80 lg:shrink-0 lg:border-b-0 lg:border-l"
    >
      <button
        type="button"
        onClick={onAddSources}
        className="flex w-full shrink-0 items-center justify-center gap-2 rounded-full bg-blue-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition hover:bg-blue-700"
      >
        <span aria-hidden className="text-lg leading-none">
          +
        </span>
        자료 추가
      </button>

      <div className="mt-5 flex shrink-0 items-center justify-between px-1">
        <h2 id="chats-heading" className="text-base font-semibold text-slate-900">
          대화 목록
        </h2>
        <button
          type="button"
          onClick={onNew}
          disabled={disabled}
          className="rounded-full px-3 py-1 text-sm shrink-0 whitespace-nowrap font-medium text-blue-700 ring-1 ring-inset ring-blue-200 transition hover:bg-blue-50 disabled:opacity-50"
        >
          새 대화
        </button>
      </div>

      {error ? <ErrorNotice info={error} className="mt-3 p-3 text-xs" /> : null}
      {chats.length ? (
        <ul className="mt-3 max-h-48 space-y-0.5 overflow-y-auto lg:max-h-none lg:min-h-0 lg:flex-1">
          {chats.map((chat) => (
            <li
              key={chat.id}
              className={`flex items-center rounded-xl transition ${chat.id === current ? 'bg-[#d3e3fd]' : 'hover:bg-[#f0f4f9]'}`}
            >
              <button
                type="button"
                onClick={() => onOpen(chat.id)}
                disabled={disabled}
                aria-current={chat.id === current ? 'true' : undefined}
                title={chatTitle(chat)}
                className="min-w-0 flex-1 px-3 py-2 text-left"
              >
                <span className="block truncate text-sm text-slate-800">{chatTitle(chat)}</span>
                <span className="block text-[11px] text-slate-500">
                  {chat.running ? <span className="text-blue-700">답변 작성 중 · </span> : null}
                  {formatDateTime(chat.updated_at)}
                </span>
              </button>
              <button
                type="button"
                onClick={() => onDelete(chat)}
                disabled={disabled}
                aria-label={`${chatTitle(chat)} 대화 삭제`}
                title="대화 삭제"
                className="mr-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-slate-400 transition hover:bg-white hover:text-rose-600"
              >
                <svg aria-hidden viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      ) : loading ? (
        <p role="status" className="mt-6 flex items-center justify-center gap-2 text-sm text-slate-400">
          <Spinner className="h-3.5 w-3.5" />
          대화를 불러오는 중…
        </p>
      ) : error ? null : (
        <p className="mt-6 text-center text-sm leading-6 text-slate-500">
          아직 대화가 없어요.
          <br />
          <span className="text-xs">질문을 보내면 여기에 저장돼요.</span>
        </p>
      )}
    </aside>
  );
}

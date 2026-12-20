import { Spinner } from './ui';

/** SF Symbols `square.and.arrow.up`: a tray open at the top with an arrow rising from its centre. */
function ShareIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="h-[18px] w-[18px]"
    >
      <path d="M8.5 9.5H7.5a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-7a2 2 0 0 0-2-2h-1" />
      <path d="M12 14.5V3.5" />
      <path d="M8.75 6.75 12 3.5l3.25 3.25" />
    </svg>
  );
}

/** Dark round icon button with a hover/focus tooltip; `label` is both the tooltip and the accessible name. */
export function ShareButton({
  label,
  busy = false,
  disabled = false,
  onClick,
}: {
  label: string;
  busy?: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <span className="group relative inline-flex">
      <button
        type="button"
        onClick={onClick}
        disabled={disabled || busy}
        aria-label={label}
        aria-busy={busy || undefined}
        className="flex h-9 w-9 items-center justify-center rounded-full bg-[#18181b] text-white shadow-sm ring-1 ring-black/5 transition hover:scale-105 hover:bg-[#27272a] hover:ring-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-400 focus-visible:ring-offset-2 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:scale-100 disabled:hover:bg-[#18181b]"
      >
        {busy ? <Spinner className="border-white/30 border-t-white" /> : <ShareIcon />}
      </button>
      <span
        aria-hidden
        className="pointer-events-none absolute right-0 top-full z-10 mt-2 whitespace-nowrap rounded-lg bg-[#18181b] px-2.5 py-1 text-xs font-medium text-white opacity-0 shadow-lg transition group-hover:opacity-100 group-has-[:focus-visible]:opacity-100"
      >
        {label}
      </span>
    </span>
  );
}

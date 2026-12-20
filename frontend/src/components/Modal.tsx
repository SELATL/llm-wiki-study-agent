import { useId, useLayoutEffect, useRef, type ReactNode } from 'react';

// Mount to open, unmount to close. Esc and backdrop clicks call onClose, which may decline by staying mounted.
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const pressedBackdrop = useRef(false);

  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    // close() returns focus to the element that opened the dialog.
    return () => dialog.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      // Browsers may skip the cancellable step on a repeated Esc and close directly; reopen if the parent kept us.
      // A stale close event (StrictMode remount, unmount) finds the dialog open again or detached.
      onClose={(e) => {
        const dialog = e.currentTarget;
        if (dialog.open || !dialog.isConnected) return;
        onClose();
        window.setTimeout(() => {
          if (dialog.isConnected && !dialog.open) dialog.showModal();
        });
      }}
      onPointerDown={(e) => {
        pressedBackdrop.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (pressedBackdrop.current && e.target === e.currentTarget) onClose();
      }}
      className="m-auto w-[min(40rem,calc(100vw-2rem))] overflow-hidden rounded-3xl bg-white p-0 text-slate-800 shadow-xl backdrop:bg-slate-900/40"
    >
      <div className="max-h-[calc(100vh-2rem)] overflow-y-auto p-6">
        <h2 id={titleId} className="text-lg font-semibold text-slate-900">
          {title}
        </h2>
        {children}
      </div>
    </dialog>
  );
}

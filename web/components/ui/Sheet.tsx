"use client";

import * as React from "react";

// Bottom-sheet modal. Click backdrop or Esc to close. No portal — sits inline.
export function Sheet({
  open, onClose, title, children,
}: {
  open: boolean;
  onClose: () => void;
  title?: string;
  children: React.ReactNode;
}) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center">
      <div className="absolute inset-0 bg-cocoa-900/40 backdrop-blur-sm" onClick={onClose} aria-hidden />
      <div
        role="dialog"
        aria-modal="true"
        className="relative w-full border border-cream-300 bg-cream-50 p-5 shadow-xl shadow-brand-900/15 sm:max-w-md rounded-t-3xl sm:rounded-3xl"
      >
        {/* Drag handle — purely decorative on mobile bottom-sheet. */}
        <div aria-hidden className="mx-auto mb-3 h-1 w-10 rounded-full bg-taupe-200 sm:hidden" />
        {title && (
          <h3 className="mb-3 text-base font-semibold tracking-tight text-cocoa-900">{title}</h3>
        )}
        {children}
      </div>
    </div>
  );
}

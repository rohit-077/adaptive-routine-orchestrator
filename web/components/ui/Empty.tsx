import { Sunrise, AlertCircle } from "lucide-react";

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-3xl border border-cream-300 bg-cream-50 p-8 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-100 text-brand-700">
        <Sunrise size={22} strokeWidth={1.8} aria-hidden />
      </div>
      <p className="mt-1 text-sm font-medium text-cocoa-900">{title}</p>
      {hint && <p className="text-xs leading-relaxed text-cocoa-500">{hint}</p>}
    </div>
  );
}

export function ErrorBanner({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="flex gap-2.5 rounded-2xl border border-brand-200 bg-brand-50 p-3 text-sm text-brand-900">
      <AlertCircle size={18} strokeWidth={2} className="mt-0.5 shrink-0 text-brand-700" aria-hidden />
      <div>
        <p className="font-medium">{title}</p>
        {detail && <p className="mt-0.5 text-xs leading-relaxed text-brand-800">{detail}</p>}
      </div>
    </div>
  );
}

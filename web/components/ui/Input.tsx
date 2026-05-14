"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";

/* ---------------------------------------------------------------- shared */

function fieldClasses(error?: string): string {
  const base =
    "block w-full rounded-2xl border bg-cream-50 px-4 py-2.5 text-sm text-cocoa-900 placeholder:text-cocoa-400 transition-colors focus:outline-none focus:ring-2 disabled:opacity-60 disabled:cursor-not-allowed";
  const tone = error
    ? "border-brand-500 focus:border-brand-600 focus:ring-brand-500/40"
    : "border-taupe-300 hover:border-taupe-500 focus:border-brand-500 focus:ring-brand-500/30";
  return `${base} ${tone}`;
}

function Label({ htmlFor, children }: { htmlFor?: string; children: React.ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="block text-xs font-medium text-cocoa-700">
      {children}
    </label>
  );
}

function Helper({ error, hint }: { error?: string; hint?: string }) {
  if (error) return <p className="text-[11px] font-medium text-brand-700">{error}</p>;
  if (hint) return <p className="text-[11px] text-cocoa-500">{hint}</p>;
  return null;
}

/* ----------------------------------------------------------------- Input */

type InputProps = React.InputHTMLAttributes<HTMLInputElement> & {
  label?: string;
  hint?: string;
  error?: string;
  /** Optional leading icon (lucide component). Rendered inside the field on the left. */
  leadingIcon?: React.ReactNode;
};

export function Input({
  label, hint, error, leadingIcon, className = "", id, ...rest
}: InputProps) {
  const reactId = React.useId();
  const inputId = id ?? reactId;
  const hasIcon = !!leadingIcon;
  return (
    <div className="space-y-1">
      {label && <Label htmlFor={inputId}>{label}</Label>}
      <div className="relative">
        {hasIcon && (
          <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-cocoa-400">
            {leadingIcon}
          </span>
        )}
        <input
          id={inputId}
          className={`${fieldClasses(error)} ${hasIcon ? "pl-10" : ""} ${className}`}
          {...rest}
        />
      </div>
      <Helper error={error} hint={hint} />
    </div>
  );
}

/* -------------------------------------------------------------- Textarea */

type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label?: string;
  hint?: string;
  error?: string;
};

export function Textarea({
  label, hint, error, className = "", id, rows = 3, ...rest
}: TextareaProps) {
  const reactId = React.useId();
  const taId = id ?? reactId;
  return (
    <div className="space-y-1">
      {label && <Label htmlFor={taId}>{label}</Label>}
      <textarea
        id={taId}
        rows={rows}
        className={`${fieldClasses(error)} resize-y leading-relaxed ${className}`}
        {...rest}
      />
      <Helper error={error} hint={hint} />
    </div>
  );
}

/* ---------------------------------------------------------------- Select */

type SelectProps = React.SelectHTMLAttributes<HTMLSelectElement> & {
  label?: string;
  hint?: string;
  error?: string;
};

export function Select({
  label, hint, error, className = "", id, children, ...rest
}: SelectProps) {
  const reactId = React.useId();
  const selId = id ?? reactId;
  return (
    <div className="space-y-1">
      {label && <Label htmlFor={selId}>{label}</Label>}
      <div className="relative">
        <select
          id={selId}
          className={`${fieldClasses(error)} appearance-none pr-10 ${className}`}
          {...rest}
        >
          {children}
        </select>
        <span className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-cocoa-500">
          <ChevronDown size={16} strokeWidth={2} aria-hidden />
        </span>
      </div>
      <Helper error={error} hint={hint} />
    </div>
  );
}

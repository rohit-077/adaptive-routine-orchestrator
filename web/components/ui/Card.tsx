import * as React from "react";

export function Card({ className = "", ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`rounded-3xl border border-cream-300 bg-cream-50 p-5 shadow-sm shadow-brand-900/[0.04] ${className}`}
      {...rest}
    />
  );
}

export function CardTitle({ className = "", ...rest }: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={`text-base font-semibold tracking-tight text-cocoa-900 ${className}`}
      {...rest}
    />
  );
}

export function CardSection({ className = "", ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={`space-y-3 ${className}`} {...rest} />;
}

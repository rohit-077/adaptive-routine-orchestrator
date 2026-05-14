import * as React from "react";

type LogoProps = React.SVGProps<SVGSVGElement> & {
  size?: number;
};

/**
 * Sunrise — the primary ARO mark. A sun cresting a horizon, with rays.
 * Reads as "a new day, every day."
 */
export function LogoMark({ size = 28, className = "", ...rest }: LogoProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      width={size}
      height={size}
      role="img"
      aria-label="ARO"
      className={className}
      {...rest}
    >
      <path
        d="M 4 22 L 28 22"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
      <path
        d="M 9 22 A 7 7 0 0 1 23 22"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.6"
        strokeLinecap="round"
      />
      <path
        d="M 16 8 L 16 5 M 7.5 13.5 L 5.5 11.5 M 24.5 13.5 L 26.5 11.5 M 4 18 L 6.5 18 M 28 18 L 25.5 18"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
      />
    </svg>
  );
}

/**
 * Orbit-A — kept as a backup brand mark (the previous primary). Useful
 * for decorative chips, marketing variants, or A/B explorations.
 */
export function LogoMarkOrbit({ size = 28, className = "", ...rest }: LogoProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      width={size}
      height={size}
      role="img"
      aria-label="ARO"
      className={className}
      {...rest}
    >
      <ellipse
        cx="16"
        cy="16"
        rx="13"
        ry="5.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinecap="round"
        opacity="0.35"
        transform="rotate(-28 16 16)"
      />
      <path
        d="M 8 25.5 L 16 6.5 L 24 25.5 M 11.2 19 L 20.8 19"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="26.2" cy="9.2" r="2.1" fill="currentColor" />
    </svg>
  );
}

export function Logo({
  size = 28,
  withWordmark = true,
  className = "",
}: {
  size?: number;
  withWordmark?: boolean;
  className?: string;
}) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <LogoMark size={size} />
      {withWordmark && (
        <span
          className="font-semibold tracking-tight text-current"
          style={{ fontSize: Math.round(size * 0.78), letterSpacing: "-0.02em" }}
        >
          aro
        </span>
      )}
    </span>
  );
}

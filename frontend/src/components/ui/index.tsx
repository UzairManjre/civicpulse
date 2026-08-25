/**
 * Primitives.
 *
 * Small on purpose. Every component here exists because at least two screens
 * need it and because it encodes a rule worth enforcing once - chiefly that
 * colour only ever appears attached to meaning.
 *
 * Note what is NOT here: no Card. Cards are the fastest route to a generic
 * SaaS grid, and this product is lists and tables with real hierarchy. Where
 * something genuinely is a self-contained object - a photo of a pothole - the
 * screen composes it directly.
 */

import type { ReactNode } from "react";

import type { NodeHealth, Severity, SlaState } from "@/lib/types";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/* -------------------------------------------------------------------------- */
/* Severity                                                                    */
/* -------------------------------------------------------------------------- */

const SEVERITY_STYLE: Record<Severity, { fg: string; bg: string; label: string }> = {
  low: { fg: "text-sev-low", bg: "bg-sev-low-bg", label: "Low" },
  medium: { fg: "text-sev-medium", bg: "bg-sev-medium-bg", label: "Medium" },
  high: { fg: "text-sev-high", bg: "bg-sev-high-bg", label: "High" },
  critical: { fg: "text-sev-critical", bg: "bg-sev-critical-bg", label: "Critical" },
};

export function SeverityBadge({ severity, compact }: { severity: Severity; compact?: boolean }) {
  const style = SEVERITY_STYLE[severity];
  if (compact) {
    return (
      <span
        title={style.label}
        aria-label={`${style.label} severity`}
        className={cx("inline-block h-2 w-2 shrink-0 rounded-full", style.fg.replace("text-", "bg-"))}
      />
    );
  }
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-sm px-1.5 py-0.5 text-[11px] font-medium tracking-wide uppercase",
        style.bg,
        style.fg,
      )}
    >
      {style.label}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* SLA                                                                         */
/* -------------------------------------------------------------------------- */

const SLA_STYLE: Record<SlaState, { fg: string; label: string }> = {
  ok: { fg: "text-ink-faint", label: "On time" },
  due_soon: { fg: "text-sla-due", label: "Due soon" },
  breached: { fg: "text-sla-breached", label: "Overdue" },
  not_applicable: { fg: "text-ink-faint", label: "-" },
};

export function SlaChip({ state, children }: { state: SlaState; children: ReactNode }) {
  const style = SLA_STYLE[state];
  return (
    <span
      className={cx("num inline-flex items-center gap-1 text-xs", style.fg)}
      title={style.label}
    >
      {state === "breached" && <Dot />}
      {children}
    </span>
  );
}

function Dot() {
  return <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-current" />;
}

/* -------------------------------------------------------------------------- */
/* Status                                                                      */
/* -------------------------------------------------------------------------- */

/** Status is context, not alarm - so it stays quiet and never competes with
 *  the severity ramp for attention. */
export function StatusChip({ status, label }: { status: string; label: string }) {
  const tone =
    status === "verified"
      ? "text-status-verified"
      : status === "resolved"
        ? "text-status-resolved"
        : status === "in_progress" || status === "assigned"
          ? "text-status-progress"
          : "text-ink-muted";

  return (
    <span className={cx("inline-flex items-center gap-1.5 text-xs", tone)}>
      <span className="inline-block h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {label}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* Generic                                                                     */
/* -------------------------------------------------------------------------- */

export function Chip({
  active,
  onClick,
  children,
}: {
  active?: boolean;
  onClick?: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cx(
        "rounded-sm border px-2 py-1 text-xs transition-colors",
        active
          ? "border-ink bg-ink text-ink-inverse"
          : "border-line text-ink-muted hover:border-line-strong hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

export function Button({
  variant = "secondary",
  type = "button",
  disabled,
  onClick,
  children,
  className,
}: {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  type?: "button" | "submit";
  disabled?: boolean;
  onClick?: () => void;
  children: ReactNode;
  className?: string;
}) {
  const styles = {
    primary: "bg-ink text-ink-inverse hover:opacity-90",
    secondary: "border border-line-strong text-ink hover:bg-sunken",
    ghost: "text-ink-muted hover:text-ink hover:bg-sunken",
    danger: "border border-sev-critical text-sev-critical hover:bg-sev-critical-bg",
  }[variant];

  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      className={cx(
        "inline-flex min-h-[36px] items-center justify-center gap-2 rounded-md px-3 text-sm font-medium transition-all disabled:cursor-not-allowed disabled:opacity-40",
        styles,
        className,
      )}
    >
      {children}
    </button>
  );
}

/** A statistic with its label. Deliberately not a card: no border, no
 *  background, no shadow - just hierarchy. */
export function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: string;
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[11px] tracking-wide text-ink-faint uppercase">{label}</span>
      <span className={cx("num text-lg leading-none font-medium", tone ?? "text-ink")}>{value}</span>
      {sub && <span className="text-xs text-ink-faint">{sub}</span>}
    </div>
  );
}

export function EmptyState({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 px-4 py-12">
      <p className="text-sm text-ink-muted">{title}</p>
      {action}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 px-4 py-8 text-sm text-ink-faint">
      <span className="h-3 w-3 animate-spin rounded-full border border-current border-t-transparent" />
      {label ?? "Loading"}
    </div>
  );
}

export function ErrorState({ error, hint }: { error: unknown; hint?: string }) {
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="px-4 py-8">
      <p className="text-sm text-sev-critical">{message}</p>
      {hint && <p className="mt-1 text-xs text-ink-faint">{hint}</p>}
    </div>
  );
}

export function NodeHealthDot({ health }: { health: NodeHealth }) {
  const tone =
    health === "faulted"
      ? "bg-node-faulted"
      : health === "degraded"
        ? "bg-node-degraded"
        : "bg-node-ok";
  return <span className={cx("inline-block h-2 w-2 rounded-full", tone)} title={health} />;
}

/** A horizontal rule that reads as structure rather than decoration. */
export function Divider({ className }: { className?: string }) {
  return <hr className={cx("border-0 border-t border-line", className)} />;
}

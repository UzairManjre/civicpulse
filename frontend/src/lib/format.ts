/**
 * Display formatting.
 *
 * Numbers here are rounded harder than the data supports on purpose. A blast
 * radius of 3.0112 or "23,439 people affected" invites a precision argument the
 * underlying estimates cannot win; "3.0" and "23k" say the same thing and stay
 * defensible.
 */

export function shortCount(n: number): string {
  if (n >= 10_000) return `${Math.round(n / 1000)}k`;
  if (n >= 1_000) return `${(n / 1000).toFixed(1).replace(/\.0$/, "")}k`;
  return String(Math.round(n));
}

export function score(n: number): string {
  return n.toFixed(0);
}

export function blast(n: number): string {
  return n.toFixed(1);
}

/** "6 days ago", "in 4 hours" - relative, because on a worklist the age is the
 *  point and the timestamp is not. */
export function relativeTime(iso: string | null): string {
  if (!iso) return "-";
  const then = new Date(iso).getTime();
  const deltaMinutes = Math.round((then - Date.now()) / 60_000);
  const abs = Math.abs(deltaMinutes);

  const units: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ["minute", 60],
    ["hour", 24],
    ["day", 30],
    ["month", 12],
  ];

  let value = deltaMinutes;
  let unit: Intl.RelativeTimeFormatUnit = "minute";
  let remaining = abs;

  for (const [name, limit] of units) {
    unit = name;
    if (remaining < limit) break;
    remaining = Math.round(remaining / limit);
    value = Math.sign(deltaMinutes) * remaining;
    unit = name === "minute" ? "hour" : name === "hour" ? "day" : name === "day" ? "month" : "year";
  }

  return new Intl.RelativeTimeFormat("en", { numeric: "auto" }).format(value, unit);
}

export function absoluteTime(iso: string | null): string {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Hours remaining on an SLA, phrased for a person under time pressure. */
export function slaLabel(deadline: string | null, state: string): string {
  if (state === "not_applicable" || !deadline) return "-";
  const hours = (new Date(deadline).getTime() - Date.now()) / 3_600_000;
  if (hours < 0) {
    const over = Math.abs(hours);
    return over >= 48 ? `${Math.round(over / 24)}d over` : `${Math.round(over)}h over`;
  }
  return hours >= 48 ? `${Math.round(hours / 24)}d left` : `${Math.round(hours)}h left`;
}

export function titleCase(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

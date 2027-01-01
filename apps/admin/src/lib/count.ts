// Counts in admin's English labels (R24): "1 issue to look at", "2 issues to look at".
// `word` picks the noun for a count; `count` adds the number (en-US grouping).

/** The singular for exactly 1 (or "1"), else the plural (default: singular + "s"). */
export function word(n: unknown, one: string, many = `${one}s`): string {
  return Number(n) === 1 ? one : many;
}

/** "1 issue", "2 issues", "1,204 orders". */
export function count(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString("en-US")} ${word(n, one, many)}`;
}

/** R86: how late an order is, readable at any size: "12 min late", "3 h 5 min late", "11 days late". */
export function lateBy(minutes: number): string {
  const m = Math.max(0, Math.round(minutes));
  if (m < 60) return `${m} min late`;
  if (m < 24 * 60) return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""} late`;
  return `${count(Math.floor(m / (24 * 60)), "day")} late`;
}

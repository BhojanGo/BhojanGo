// R84: how many of a row's chips show whole, in order, in `room` px; the rest wait behind a More button (`more` px wide).
// Pure (test/chip-fit.test.ts). The first chip (the status) always shows: it wraps its own words instead.
export function fitChips(widths: readonly number[], room: number, more: number, gap: number): number {
  const total = widths.reduce((a, w) => a + w, 0) + gap * Math.max(0, widths.length - 1);
  if (total <= room) return widths.length;
  let used = more;
  let n = 0;
  for (const w of widths) {
    if (used + gap + w > room) break;
    used += gap + w;
    n += 1;
  }
  return Math.max(1, n);
}

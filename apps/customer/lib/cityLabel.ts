// The home header's place: "Hyderabad, TS" when there is room, just "Hyderabad" at a large text size. R60: the state used to be
// cut off at the end of the line ("Hyderabad, ." with the state missing); the city is the part a person needs, so the state goes first.
/** At and above this text-size setting the state is dropped. */
export const STATE_DROPPED_FROM = 1.3;

export function cityLabel(city: string | null | undefined, state: string | null | undefined, fontScale: number, place: (city: string, state: string) => string): string | null {
  const c = (city ?? "").trim();
  if (!c) return null;
  const s = (state ?? "").trim();
  return s && fontScale < STATE_DROPPED_FROM ? place(c, s) : c;
}

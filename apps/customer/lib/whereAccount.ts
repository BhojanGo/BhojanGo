// R61/R62: what the drop point does when the signed-in account changes (lib/where.ts). Pure, for node --test.
// A saved address belongs to the account that saved it: when the account changes it is dropped, and the new account's own
// is looked up once that account is known. A session can say signed-in a moment before its user loads: the point was dropped
// then (no id yet), and when the id came the point was already empty, so nothing looked for the new account's address (the
// bag sat on "Where should it go?" with its bill never asked for). `owed` carries the look-up over to when the id comes.

export interface Tracker {
  whose: string | null;
  owed: boolean;
}

export interface Step {
  next: Tracker;
  /** drop the point (it was the previous account's) */
  reset: boolean;
  /** look up this account's saved address now */
  locate: boolean;
}

export function accountStep(t: Tracker, status: string, userId: string | null | undefined, pointIsSaved: boolean): Step {
  const id = status === "signed-in" ? (userId ?? null) : null;
  if (id === t.whose || (id === null && status === "loading")) return { next: t, reset: false, locate: false };
  const reset = t.whose !== null || pointIsSaved;
  const owed = t.owed || reset;
  const locate = !!id && owed;
  return { next: { whose: id, owed: owed && !locate }, reset, locate };
}

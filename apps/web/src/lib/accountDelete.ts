// The account deletion page (app/account/delete), its pure part (node --test runs it).

/** Where a person who can't sign in asks for deletion (also in each app's Play listing). */
export const SUPPORT_EMAIL = "bhojango.in@gmail.com";

/**
 * Why the server didn't delete the account, as a message key (mobile-core's deleteAccountProblem does the same in
 * the apps): 409 MONEY_OWED (a payout to them isn't paid yet, with the amount) or ORDERS_IN_PROGRESS; else "try again".
 */
export function deleteProblemKey(e: unknown): { key: string; amount?: string } {
  const err = e as { status?: number; body?: { detail?: { code?: string; amount?: string } } } | null;
  const d = err?.body?.detail;
  if (err?.status === 409 && d?.code === "MONEY_OWED") return { key: "account.delete.money_owed", amount: d.amount ?? "" };
  if (err?.status === 409 && d?.code === "ORDERS_IN_PROGRESS") return { key: "account.delete.orders_in_progress" };
  return { key: "account.privacy.failed" };
}

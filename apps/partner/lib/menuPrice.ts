// R58: a dish's price on the menu list. Rupees read whole on menus (R36), so Rs 110 shows as 110, not 110.00;
// the owner who set Rs 110.50 still sees the paise (nothing is hidden). Other currencies keep cents (29.00).
// Bills, statements and the accept button stay two decimals everywhere.
export function menuPrice(value: string | number | null | undefined, currency: string | null | undefined,
  whole: (n: number) => string, cents: (n: number) => string): string {
  const n = Number(value ?? 0);
  return currency === "INR" && Number.isFinite(n) && Math.round(n * 100) % 100 === 0 ? whole(n) : cents(n); // data-ok: R36 whole-rupee menu rule
}

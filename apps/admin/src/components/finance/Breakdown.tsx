/**
 * R50: a restaurant's payout line by line, the same lines as the tablet and the API (statements.breakdown):
 * Food sales − Card fees − Refunds − Held for disputes ± Carried from last week = the amount. The R49 "Week so far"
 * showed $53.91 for $82.91 earned and never said the $29.00 was a chargeback hold.
 */
import { money } from "@/lib/ops";

export interface BreakdownLine { code: string; amount: string }

const LABEL: Record<string, string> = {
  food_sales: "Food sales", commission: "Commission", commission_tax: "Tax on commission", tds: "Tax deducted at source (TDS)",
  card_fees: "Card fees", offers: "Restaurant's offers", tax_collected: "Tax the restaurant collects", refunds: "Refunds",
  disputes: "Held for disputes", carried_in: "Carried from last week",
};

export function breakdownLabel(l: BreakdownLine, total: string): string {
  if (l.code === "total") return total;
  if (l.code === "disputes" && Number(l.amount) > 0) return "Released from disputes";
  return LABEL[l.code] ?? l.code;
}

export function Breakdown({ id, lines, currency, total }: { id: string; lines: BreakdownLine[]; currency: string; total: string }) {
  return (
    <table className="w-full text-left text-small tabular-nums" data-testid={`breakdown-${id}`}>
      <tbody>
        {lines.map((l) => (
          <tr key={l.code} data-testid={`breakdown-line-${l.code}`} className={l.code === "total" ? "border-t border-line font-semibold" : undefined}>
            <td className="py-0.5">{breakdownLabel(l, total)}</td>
            <td className="py-0.5 text-right" data-testid={`breakdown-amount-${l.code}`}>
              {Number(l.amount) < 0 ? `− ${money(String(Math.abs(Number(l.amount))), currency, 2)}` : money(l.amount, currency, 2)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

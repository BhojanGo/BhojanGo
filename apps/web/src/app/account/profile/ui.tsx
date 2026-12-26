// The profile page's building blocks (WebProfile): section cards, rows, buttons.
import type { ReactNode } from "react";

export const card = "scroll-mt-24 rounded-3xl border border-[#E2E7E8] px-5 py-5 md:px-7 md:py-6";
export const h2 = "text-h2";
export const link = "inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center font-bold md:min-h-6 md:min-w-6 text-[#0B5D66] hover:text-[#083F46] disabled:opacity-60";
export const input = "mt-1 block min-h-11 w-full rounded-xl border-[1.5px] border-[#C9D3D4] bg-white px-3 text-body text-[#111418] focus:border-[#0B5D66] focus:outline-none";
export const primary = "flex min-h-11 max-w-full shrink-0 items-center justify-center py-1.5 text-center rounded-full bg-[#0B5D66] px-5 font-bold text-white hover:bg-[#083F46] disabled:opacity-60";
export const ghost = "flex min-h-11 max-w-full shrink-0 items-center justify-center py-1.5 text-center rounded-full border-[1.5px] border-[#C9D3D4] px-5 font-bold text-[#111418] hover:bg-[#F4F6F6] disabled:opacity-60";

/** A labelled row: label | value (+ note) | action. Phone: the label sits above. */
export function Row({ label, children, note, action }: { label: ReactNode; children: ReactNode; note?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-[#EEF1F1] py-4 md:py-[18px] lg:flex-nowrap">
      {/* R66: the label beside the value only with the room for both (at 768 the side menu left the value one letter wide) */}
      <span className="w-full text-label text-muted lg:w-50 lg:shrink-0">{label}</span>
      <span className="min-w-0 flex-grow">
        <b className="block break-words text-label">{children}</b>
        {note && <span className="mt-[2px] block text-small text-muted">{note}</span>}
      </span>
      {action}
    </div>
  );
}

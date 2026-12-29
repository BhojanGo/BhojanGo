"use client";
// /signin and /signup (round 8, D5; R75): "Phone" and "Email" as one segmented control (two equal halves; the chosen
// one a white pill in Peacock text; the focus ring shows for keyboard users only; arrow keys move between them, per the
// WAI-ARIA tabs pattern), Google below both.
import { useRef, useState, type ReactNode } from "react";

import { useT } from "@/lib/i18n";

export type Way = "phone" | "email";
const WAYS: Way[] = ["phone", "email"];

export function SignInTabs({ initial, title, sub, phone, email, after }: {
  initial: Way; title: string; sub?: string; phone: ReactNode; email: ReactNode; after?: ReactNode;
}) {
  const t = useT();
  const [way, setWay] = useState<Way>(initial);
  const tabs = useRef<Record<Way, HTMLButtonElement | null>>({ phone: null, email: null });

  function choose(next: Way, focus = false) {
    setWay(next);
    // Arrow keys keep focus on the tab (WAI-ARIA tabs); the new panel's first field
    // autofocuses as it mounts, so focus the tab again once it has.
    if (focus) window.setTimeout(() => tabs.current[next]?.focus(), 0);
    // Keep the choice in the address (a link or a reload opens the same tab).
    const url = new URL(window.location.href);
    url.searchParams.set("way", next);
    window.history.replaceState(window.history.state, "", url);
  }

  return (
    <div>
      <h1 className="m-0 text-h1">{title}</h1>
      {sub && <p className="m-0 mt-1 text-body text-muted [@media(max-height:760px)]:hidden">{sub}</p>}
      {/* a segmented control: one track, the chosen side a white pill (no outline, no inner box) */}
      <div role="tablist" aria-label={t("auth.ways_label")} className="mt-4 grid grid-cols-2 gap-1 rounded-full bg-line-divider p-1">
        {WAYS.map((w) => {
          const on = w === way;
          return (
            <button
              key={w}
              ref={(el) => {
                tabs.current[w] = el;
              }}
              id={`tab-${w}`}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={`panel-${w}`}
              tabIndex={on ? 0 : -1}
              onClick={() => choose(w)}
              onKeyDown={(e) => {
                const i = WAYS.indexOf(w);
                if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                  e.preventDefault();
                  choose(WAYS[(i + (e.key === "ArrowRight" ? 1 : WAYS.length - 1)) % WAYS.length] as Way, true);
                }
              }}
              className={`h-tap rounded-full text-label font-bold ${on ? "bg-white text-peacock shadow-float" : "text-muted hover:text-kohl"}`}
            >
              {t(w === "phone" ? "auth.tab_phone" : "auth.tab_email")}
            </button>
          );
        })}
      </div>
      {WAYS.map((w) => (
        <div key={w} id={`panel-${w}`} role="tabpanel" aria-labelledby={`tab-${w}`} hidden={w !== way}>
          {w === way && (w === "phone" ? phone : email)}
        </div>
      ))}
      {after}
    </div>
  );
}

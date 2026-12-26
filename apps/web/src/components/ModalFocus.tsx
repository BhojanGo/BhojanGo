"use client";

import { useEffect } from "react";

const FOCUSABLE =
  'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),summary,[tabindex]:not([tabindex="-1"])';

/**
 * R65: while a modal dialog is open (any element with aria-modal="true" on screen), Tab and Shift+Tab stay inside
 * it: from its last control back to its first, and never to the page behind its overlay. Mounted once per app.
 */
export function ModalFocus() {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Tab") return;
      const modals = [...document.querySelectorAll<HTMLElement>('[aria-modal="true"]')].filter((m) => m.getClientRects().length > 0);
      const modal = modals[modals.length - 1];
      if (!modal) return;
      const items = [...modal.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((x) => x.getClientRects().length > 0);
      const active = document.activeElement as HTMLElement | null;
      if (!items.length) {
        e.preventDefault();
        return;
      }
      const first = items[0]!;
      const last = items[items.length - 1]!;
      if (!active || !modal.contains(active)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      } else if (e.shiftKey && active === first) {
        e.preventDefault();
        last.focus();
      }
    }
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);
  return null;
}

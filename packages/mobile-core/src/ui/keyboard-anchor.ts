// R64: how far a code screen scrolls with the keyboard up (pure: node tests run it). The input block always ends above
// the keyboard; a whole block above it (title, "Sent to") keeps its top when there is room.
// R81: and the scroll never stops inside a whole block: a heading half under the top bar ("Sign in to your restaurant" cut
// on a phone at the largest text) scrolls away whole when the input still shows; nothing to scroll for: the top.

export type KeepBlock = number | { y: number; h: number };

export function scrollForAnchor(anchorTop: number, anchorBottom: number, viewport: number, keeps: KeepBlock[]): number {
  const need = Math.max(0, anchorBottom + 16 - viewport); // the least scroll that shows the whole input block
  if (need === 0) return 0; // everything down to the input fits: nothing above it is cut
  const most = Math.max(need, anchorTop - 8); // never past the top of the input block
  const boxes = keeps.map((b) => (typeof b === "number" ? { y: b, h: 0 } : b));
  const block = boxes.map((b) => b.y).filter((y) => y >= need && y <= most).sort((x, y) => x - y)[0]; // a whole block's top, if one fits
  if (block !== undefined) return block;
  // a block the least scroll would cut in half goes away whole, if the input block still shows
  const cut = boxes.filter((b) => b.y < need && need < b.y + b.h && b.y + b.h <= most).map((b) => b.y + b.h);
  return cut.length ? Math.max(...cut) : need;
}

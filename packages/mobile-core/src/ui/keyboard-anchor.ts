// R64: how far a code screen scrolls with the keyboard up (pure: node tests run it). The input block always ends above
// the keyboard; a whole block above it (title, "Sent to") keeps its top when there is room.

export function scrollForAnchor(anchorTop: number, anchorBottom: number, viewport: number, keepTops: number[]): number {
  const need = Math.max(0, anchorBottom + 16 - viewport); // the least scroll that shows the whole input block
  const most = Math.max(need, anchorTop - 8); // never past the top of the input block
  const block = keepTops.filter((y) => y >= need && y <= most).sort((x, y) => x - y)[0]; // a whole block's top, if one fits
  return block ?? need;
}

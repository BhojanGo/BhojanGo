/** How many px of a box (its window y and height) a keyboard starting at keyboardTop covers. Pure (test/keyboard-overlap.test.ts). */
export function keyboardOverlap(boxY: number, boxHeight: number, keyboardTop: number): number {
  return Math.max(0, Math.round(boxY + boxHeight - keyboardTop));
}

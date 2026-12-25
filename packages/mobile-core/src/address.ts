// R63: one way to show a place: its label (Home, Work) and one formatted address, never the street twice
// ("Home · 1 Test Street · QA Fixture, 1 Test Street" on the bag). Every screen that shows an address uses this.

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

/** The address parts joined by ", ", each segment once: a segment already inside an earlier one is dropped. */
export function formatAddress(...parts: (string | null | undefined)[]): string {
  const out: string[] = [];
  for (const part of parts) {
    for (const seg of (part ?? "").split(",")) {
      const s = seg.trim();
      if (!s) continue;
      const n = norm(s);
      if (out.some((o) => norm(o) === n || norm(o).includes(n))) continue;
      for (let i = out.length - 1; i >= 0; i--) if (n.includes(norm(out[i]!))) out.splice(i, 1);
      out.push(s);
    }
  }
  return out.join(", ");
}

/** "Home · QA Fixture, 1 Test Street": the label, then the address; the label alone repeats nothing the address says. */
export function addressLine(label: string | null | undefined, ...parts: (string | null | undefined)[]): string {
  const address = formatAddress(...parts);
  const name = (label ?? "").trim();
  if (!name || (address && norm(address).includes(norm(name)))) return address || name;
  return address ? `${name} · ${address}` : name;
}

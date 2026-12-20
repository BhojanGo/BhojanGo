// Is this address in India? A binary search in the generated APNIC ranges (inRanges.ts). Nothing leaves the server
// and nothing about the visitor is stored.
import { IN_V4, IN_V6 } from "./inRanges.ts";

/** An IPv4 address as a number, or null. */
export function ipv4Number(ip: string): number | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(ip);
  if (!m) return null;
  let n = 0;
  for (let i = 1; i <= 4; i++) {
    const o = Number(m[i]);
    if (o > 255) return null;
    n = n * 256 + o;
  }
  return n;
}

/** The first 64 bits of an IPv6 address as 16 hex digits, or null. */
export function ipv6Hi64(ip: string): string | null {
  const addr = ip.split("%")[0]!; // a zone id
  if (!addr.includes(":") || (addr.match(/::/g) ?? []).length > 1) return null;
  const [head, tail] = addr.split("::");
  const side = (s: string | undefined) => (s ? s.split(":") : []);
  const h = side(head);
  const t = side(tail);
  if (!addr.includes("::") && h.length !== 8) return null;
  if (h.length + t.length > 8) return null;
  const groups = [...h, ...Array<string>(addr.includes("::") ? 8 - h.length - t.length : 0).fill("0"), ...t];
  let hex = "";
  for (const g of groups.slice(0, 4)) {
    if (!/^[0-9a-f]{1,4}$/i.test(g)) return null;
    hex += g.padStart(4, "0").toLowerCase();
  }
  return hex;
}

/** Is x inside one of the sorted [start, end, start, end...] ranges? */
function inRanges<T extends number | string>(ranges: readonly T[], x: T): boolean {
  let lo = 0;
  let hi = ranges.length / 2 - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (x < ranges[mid * 2]!) hi = mid - 1;
    else if (x > ranges[mid * 2 + 1]!) lo = mid + 1;
    else return true;
  }
  return false;
}

/** True when the address (IPv4, IPv6 or IPv4-mapped IPv6) is in India. Anything else, or junk, is false. */
export function isIndiaIp(raw: string | null | undefined): boolean {
  const ip = (raw ?? "").trim().replace(/^\[|\]$/g, "");
  if (!ip) return false;
  const mapped = /^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$/i.exec(ip);
  const v4 = ipv4Number(mapped ? mapped[1]! : ip);
  if (v4 !== null) return inRanges(IN_V4, v4);
  const v6 = ipv6Hi64(ip);
  return v6 !== null && inRanges(IN_V6, v6);
}

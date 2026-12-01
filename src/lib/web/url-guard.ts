/**
 * Which URLs the SERVER may fetch itself. A search result, a redirect or a robots.txt can point anywhere, so before the server makes a
 * request of its own the address is checked: http(s) only, no credentials in the URL, and a host on the public internet (no
 * localhost, private ranges, link-local or cloud-metadata addresses, whether written as 127.0.0.1, 2130706433, 0x7f000001 or
 * [::ffff:127.0.0.1]; the URL parser already turns the numeric spellings into one canonical form). Names are resolved too when the
 * runtime can, so a public name that points at a private address is refused as well.
 */

const BLOCKED_SUFFIXES = [".localhost", ".local", ".internal", ".localdomain", ".lan", ".home.arpa", ".intranet", ".corp", ".private"];

function v4Parts(host: string): number[] | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return null;
  const p = m.slice(1).map(Number);
  return p.every((n) => n >= 0 && n <= 255) ? p : null;
}

/** Whether an IPv4 address (four numbers) belongs to the public internet. */
export function isPublicIPv4(p: readonly number[]): boolean {
  const [a, b, c] = p as [number, number, number, number];
  if (a === 0 || a === 10 || a === 127) return false; /* this network, private, loopback */
  if (a === 100 && b >= 64 && b <= 127) return false; /* carrier-grade NAT */
  if (a === 169 && b === 254) return false; /* link-local, including the cloud metadata address */
  if (a === 172 && b >= 16 && b <= 31) return false;
  if (a === 192 && b === 168) return false;
  if (a === 192 && b === 0 && (c === 0 || c === 2)) return false; /* protocol assignments, TEST-NET-1 */
  if (a === 198 && (b === 18 || b === 19)) return false; /* benchmarking */
  if (a === 198 && b === 51 && c === 100) return false; /* TEST-NET-2 */
  if (a === 203 && b === 0 && c === 113) return false; /* TEST-NET-3 */
  return a < 224; /* multicast, reserved and broadcast are not hosts */
}

function expandV6(host: string): number[] | null {
  let h = host.toLowerCase();
  const dotted = /^(.*:)(\d{1,3}(?:\.\d{1,3}){3})$/.exec(h);
  if (dotted) {
    const q = v4Parts(dotted[2]!);
    if (!q) return null;
    h = `${dotted[1]}${((q[0]! << 8) | q[1]!).toString(16)}:${((q[2]! << 8) | q[3]!).toString(16)}`;
  }
  const halves = h.split("::");
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(":") : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(":") : [];
  const missing = 8 - head.length - tail.length;
  if (halves.length === 1 ? missing !== 0 : missing < 0) return null;
  const groups = [...head, ...Array<string>(halves.length === 2 ? missing : 0).fill("0"), ...tail];
  if (groups.length !== 8) return null;
  const nums = groups.map((g) => (/^[0-9a-f]{1,4}$/.test(g) ? parseInt(g, 16) : Number.NaN));
  return nums.some(Number.isNaN) ? null : nums;
}

/** Whether an IPv6 address (any spelling) belongs to the public internet. Addresses that embed an IPv4 one are judged by it. */
export function isPublicIPv6(host: string): boolean {
  const g = expandV6(host);
  if (!g) return false;
  const [g0, g1, g2, g3, g4, g5, g6, g7] = g as [number, number, number, number, number, number, number, number];
  const v4 = (hi: number, lo: number): number[] => [hi >> 8, hi & 255, lo >> 8, lo & 255];
  if (g0 === 0 && g1 === 0 && g2 === 0 && g3 === 0 && g4 === 0) {
    if (g5 === 0xffff) return isPublicIPv4(v4(g6, g7)); /* ::ffff:a.b.c.d */
    return false; /* ::, ::1 and the deprecated ::a.b.c.d */
  }
  if (g0 === 0x64 && g1 === 0xff9b && g2 === 0 && g3 === 0 && g4 === 0 && g5 === 0) return isPublicIPv4(v4(g6, g7)); /* NAT64 */
  if (g0 === 0x2002) return isPublicIPv4(v4(g1, g2)); /* 6to4 */
  if ((g0 & 0xfe00) === 0xfc00) return false; /* unique local */
  if ((g0 & 0xffc0) === 0xfe80 || (g0 & 0xffc0) === 0xfec0) return false; /* link-local, site-local */
  if ((g0 & 0xff00) === 0xff00) return false; /* multicast */
  if (g0 === 0x2001 && (g1 === 0x0db8 || g1 === 0)) return false; /* documentation, Teredo */
  if (g0 === 0x0100 && g1 === 0 && g2 === 0 && g3 === 0) return false; /* discard-only */
  return true;
}

/** The syntactic check: no network, no DNS. */
export function isPublicHttpUrl(input: string | URL): boolean {
  let u: URL;
  try { u = typeof input === "string" ? new URL(input) : input; } catch { return false; }
  if (u.protocol !== "http:" && u.protocol !== "https:") return false;
  if (u.username || u.password) return false;
  const host = u.hostname.toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
  if (!host) return false;
  if (host.includes(":")) return isPublicIPv6(host);
  const four = v4Parts(host);
  if (four) return isPublicIPv4(four);
  if (/^[\d.]+$/.test(host) || /^0x[0-9a-f]+$/i.test(host)) return false; /* a number that did not parse as an address is not a host either */
  if (host === "localhost" || !host.includes(".")) return false; /* single-label names are intranet hosts */
  return !BLOCKED_SUFFIXES.some((s) => host.endsWith(s));
}

/** Resolves a host name to its addresses. Null means this runtime cannot resolve names (the syntactic check then has to suffice). */
export type Lookup = (host: string) => Promise<string[] | null>;

export const nodeLookup: Lookup = async (host) => {
  try {
    const name = "node:dns/promises"; /* a variable, so bundlers for runtimes without DNS leave it alone */
    const dns = (await import(/* @vite-ignore */ name)) as { lookup: (h: string, o: { all: true; verbatim: true }) => Promise<{ address: string }[]> };
    const found = await Promise.race([dns.lookup(host, { all: true, verbatim: true }), new Promise<null>((r) => setTimeout(() => r(null), 2500))]);
    return found ? found.map((a) => a.address) : null;
  } catch {
    return null;
  }
};

/** The full check before the server fetches something itself: the URL is public, and so is every address its name resolves to. */
export async function isSafeToFetch(input: string | URL, lookup: Lookup = nodeLookup): Promise<boolean> {
  if (!isPublicHttpUrl(input)) return false;
  const host = new URL(input).hostname.replace(/^\[|\]$/g, "");
  if (host.includes(":") || v4Parts(host)) return true; /* a literal address was already judged */
  const addresses = await lookup(host).catch(() => null);
  if (addresses === null) return true;
  if (!addresses.length) return false;
  return addresses.every((a) => { const four = v4Parts(a); return four ? isPublicIPv4(four) : isPublicIPv6(a); });
}

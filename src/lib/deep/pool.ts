/**
 * Parallel retrieval for Deep Research: a fixed-size async worker pool with a per-domain minimum interval (politeness),
 * URL dedupe (canonical form), content-hash dedupe and an in-memory cache. It measures its own throughput (pages/min) so the
 * report states what was actually achieved instead of a claimed number.
 */

export type FetchResult = { url: string; text: string; ms: number; cached: boolean; hash: string };
export type PoolStats = { requested: number; fetched: number; cached: number; dupUrl: number; dupContent: number; failed: number; ms: number; pagesPerMin: number };

const cache = new Map<string, { text: string; at: number }>();
const CACHE_MS = 30 * 60_000;
const CACHE_MAX = 400;

export async function sha256(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

const normaliseForHash = (t: string) => t.toLowerCase().replace(/\s+/g, " ").trim().slice(0, 20000);

export class RetrievalPool {
  private lastHit = new Map<string, number>();
  private seenUrls = new Set<string>();
  private seenHashes = new Set<string>();
  readonly stats: PoolStats = { requested: 0, fetched: 0, cached: 0, dupUrl: 0, dupContent: 0, failed: 0, ms: 0, pagesPerMin: 0 };
  private fetchMs = 0;

  constructor(
    private readonly fetchText: (url: string) => Promise<string>,
    private readonly opts: { concurrency?: number; perDomainMs?: number; canonical?: (u: string) => string; now?: () => number; sleep?: (ms: number) => Promise<void> } = {},
  ) {}

  private canon(u: string) { return this.opts.canonical ? this.opts.canonical(u) : u; }
  private now() { return this.opts.now ? this.opts.now() : Date.now(); }
  private sleep(ms: number) { return this.opts.sleep ? this.opts.sleep(ms) : new Promise<void>((r) => setTimeout(r, ms)); }

  /** Waits until this domain may be hit again, then books the slot. */
  private async politeSlot(domain: string): Promise<void> {
    const gap = this.opts.perDomainMs ?? 1000;
    for (;;) {
      const last = this.lastHit.get(domain) ?? -Infinity;
      const wait = last + gap - this.now();
      if (wait <= 0) { this.lastHit.set(domain, this.now()); return; }
      await this.sleep(wait);
    }
  }

  /** Fetches every new URL with bounded concurrency. Duplicates (by URL or by content) are reported, not returned twice. */
  async fetchAll(urls: string[], deadline = Infinity): Promise<FetchResult[]> {
    const queue: string[] = [];
    for (const u of urls) {
      this.stats.requested++;
      const c = this.canon(u);
      if (this.seenUrls.has(c)) { this.stats.dupUrl++; continue; }
      this.seenUrls.add(c);
      queue.push(u);
    }
    const out: FetchResult[] = [];
    const t0 = this.now();
    const worker = async () => {
      for (;;) {
        const url = queue.shift();
        if (!url) return;
        if (this.now() > deadline) return;
        const key = this.canon(url);
        const t0 = this.now();
        let text = "";
        let cached = false;
        const hit = cache.get(key);
        if (hit && this.now() - hit.at < CACHE_MS) { text = hit.text; cached = true; this.stats.cached++; }
        else {
          let domain = "";
          try { domain = new URL(url).hostname; } catch { this.stats.failed++; continue; }
          await this.politeSlot(domain);
          try { text = await this.fetchText(url); } catch { text = ""; }
          if (text) {
            cache.set(key, { text, at: this.now() });
            if (cache.size > CACHE_MAX) { const first = cache.keys().next().value; if (first !== undefined) cache.delete(first); }
          }
        }
        if (!text) { this.stats.failed++; continue; }
        const hash = await sha256(normaliseForHash(text));
        if (this.seenHashes.has(hash)) { this.stats.dupContent++; continue; }
        this.seenHashes.add(hash);
        this.stats.fetched++;
        out.push({ url, text, ms: this.now() - t0, cached, hash });
      }
    };
    await Promise.all(Array.from({ length: Math.max(1, this.opts.concurrency ?? 6) }, worker));
    this.fetchMs += this.now() - t0;
    this.stats.ms = this.fetchMs; // wall time spent reading pages (model time excluded)
    this.stats.pagesPerMin = this.stats.ms > 0 ? Math.round((this.stats.fetched / this.stats.ms) * 60_000 * 10) / 10 : 0;
    return out;
  }
}

export const clearRetrievalCache = () => cache.clear();

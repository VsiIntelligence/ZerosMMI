/**
 * Source scoring for Deep Research. Pure functions, no network, so every rule is unit-tested.
 *
 *  tier 1  primary: government, intergovernmental, standards bodies, filings, peer-reviewed journals, official documentation
 *  tier 2  reputable press, wire services, industry analysts, encyclopaedias, preprint servers
 *  tier 3  everything else (blogs, forums, aggregators)
 *
 * The final weight also counts recency, visible authorship and SEO-spam signals. Copies of one story (near-duplicate text)
 * are grouped into one "independence cluster" so a wire story syndicated twenty times still counts once.
 */

export type Tier = 1 | 2 | 3;

const TIER1_SUFFIX = [/\.gov$/, /\.gov\.[a-z]{2}$/, /\.mil$/, /\.edu$/, /\.ac\.[a-z]{2}$/, /\.edu\.[a-z]{2}$/, /\.gc\.ca$/, /\.gouv\.fr$/, /\.bund\.de$/, /\.nic\.in$/, /\.go\.jp$/, /\.int$/];
const TIER1_DOMAINS = [
  "europa.eu", "un.org", "who.int", "worldbank.org", "imf.org", "oecd.org", "sec.gov", "federalregister.gov", "legislation.gov.uk",
  "iso.org", "w3.org", "ietf.org", "rfc-editor.org", "whatwg.org", "ecma-international.org", "ieee.org", "nist.gov",
  "nature.com", "science.org", "cell.com", "thelancet.com", "nejm.org", "bmj.com", "jamanetwork.com", "plos.org", "pnas.org",
  "springer.com", "sciencedirect.com", "wiley.com", "acm.org", "pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "cochranelibrary.com",
  "developer.mozilla.org", "docs.python.org", "nodejs.org", "react.dev", "kubernetes.io", "learn.microsoft.com", "developer.apple.com",
  "huggingface.co", "github.com", "investor.gov", "rbi.org.in", "sebi.gov.in", "federalreserve.gov", "ecb.europa.eu", "bls.gov", "census.gov",
];
const TIER2_DOMAINS = [
  "reuters.com", "apnews.com", "afp.com", "bbc.com", "bbc.co.uk", "nytimes.com", "washingtonpost.com", "wsj.com", "ft.com", "economist.com",
  "bloomberg.com", "theguardian.com", "npr.org", "cnbc.com", "cnn.com", "aljazeera.com", "thehindu.com", "indianexpress.com", "hindustantimes.com",
  "livemint.com", "economictimes.indiatimes.com", "lemonde.fr", "spiegel.de", "nikkei.com", "scmp.com", "abc.net.au", "cbc.ca",
  "techcrunch.com", "theverge.com", "wired.com", "arstechnica.com", "technologyreview.com", "ieee.org", "statista.com", "pewresearch.org",
  "gartner.com", "mckinsey.com", "britannica.com", "wikipedia.org", "arxiv.org", "biorxiv.org", "medrxiv.org", "ssrn.com", "scientificamerican.com",
  "newscientist.com", "axios.com", "politico.com", "forbes.com", "fortune.com", "time.com", "theatlantic.com", "vox.com", "zdnet.com",
];

const endsWithDomain = (host: string, d: string): boolean => host === d || host.endsWith(`.${d}`);

/** Official docs of a product usually live on docs./developer. subdomains of the vendor. */
const OFFICIAL_DOCS = /^(docs|developer|developers|dev|api|support|help|learn|investor|investors|ir|newsroom|press)\./;

export function tierOf(domain: string): Tier {
  const host = domain.toLowerCase().replace(/^www\./, "");
  if (TIER1_SUFFIX.some((re) => re.test(host)) || TIER1_DOMAINS.some((d) => endsWithDomain(host, d))) return 1;
  if (OFFICIAL_DOCS.test(host)) return 1;
  if (TIER2_DOMAINS.some((d) => endsWithDomain(host, d))) return 2;
  return 3;
}

/** 0 (clean) .. 1 (almost certainly SEO spam or a content farm). */
export function spamScore(url: string, title: string, body: string): number {
  let s = 0;
  const host = (() => { try { return new URL(url).hostname; } catch { return ""; } })();
  if ((host.match(/-/g) ?? []).length >= 3) s += 0.25;
  if (/\d{3,}/.test(host)) s += 0.15;
  if (/\b(top|best)\s*\d+\b|\b\d+\s+(best|top)\b/i.test(title)) s += 0.2;
  if (/\b(coupon|promo code|casino|betting|essay writing|buy followers|cheap)\b/i.test(title + " " + body.slice(0, 2000))) s += 0.4;
  const words = body.split(/\s+/).filter(Boolean).length;
  if (words && words < 120) s += 0.15;
  const affiliate = (body.match(/\b(affiliate|sponsored|we may earn a commission)\b/gi) ?? []).length;
  if (affiliate >= 2) s += 0.15;
  return Math.min(1, s);
}

export const hasAuthor = (body: string): boolean => /\b(by|author|written by|reviewed by)\s*[:\-]?\s+[A-Z][a-z]+(\s+[A-Z][a-z.]+){0,3}\b/.test(body.slice(0, 3000));

/** 1 for this week, falling to about 0.3 after three years. Unknown dates sit at 0.6. */
export function recencyScore(published: string | undefined, now = Date.now()): number {
  if (!published) return 0.6;
  const t = Date.parse(published);
  if (!Number.isFinite(t)) return 0.6;
  const days = Math.max(0, (now - t) / 86_400_000);
  return Math.max(0.3, Math.min(1, 1 - Math.log10(1 + days / 7) / 3.5));
}

export function sourceWeight(args: { tier: Tier; spam: number; recency: number; author: boolean }): number {
  const base = args.tier === 1 ? 1 : args.tier === 2 ? 0.75 : 0.4;
  return Math.round(Math.max(0, base * (0.7 + 0.3 * args.recency) * (1 - 0.8 * args.spam) * (args.author ? 1.05 : 1)) * 1000) / 1000;
}

/* ------------------------------------------------------------------ independence */

/** 5-word shingles of normalised text. */
export function shingles(text: string, k = 5): Set<string> {
  const words = text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean).slice(0, 1500);
  const out = new Set<string>();
  for (let i = 0; i + k <= words.length; i++) out.add(words.slice(i, i + k).join(" "));
  return out;
}

export function jaccard(a: Set<string>, b: Set<string>): number {
  if (!a.size || !b.size) return 0;
  let inter = 0;
  const [small, big] = a.size < b.size ? [a, b] : [b, a];
  for (const x of small) if (big.has(x)) inter++;
  return inter / (a.size + b.size - inter);
}

/**
 * Groups documents whose text is a near-copy of another (syndicated wire stories, scraped mirrors). Returns a cluster id per
 * document; documents in the same cluster are NOT independent confirmations of each other.
 */
export function independenceClusters(texts: string[], threshold = 0.45): number[] {
  const sh = texts.map((t) => shingles(t));
  const cluster = texts.map((_, i) => i);
  const find = (i: number): number => (cluster[i] === i ? i : (cluster[i] = find(cluster[i]!)));
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) {
      if (find(i) === find(j)) continue;
      if (jaccard(sh[i]!, sh[j]!) >= threshold) cluster[find(j)] = find(i);
    }
  }
  return texts.map((_, i) => find(i));
}

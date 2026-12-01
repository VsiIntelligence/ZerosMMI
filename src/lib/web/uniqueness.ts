/**
 * Uniqueness Guard for Code mode. Every site Zeros builds for a person is fingerprinted (archetype, layout system, motion pattern,
 * palette, font families, primary hue); the next site may not repeat a recent layout, motion pattern, font family or a near-identical
 * primary hue, and never ships the clichés the spec bans (default Tailwind blue, purple-on-purple gradients). Art direction
 * (concepts.ts) already steers away from recent archetypes; this guard is the safety net that mutates whatever still repeats.
 * The ledger is per user (keyed by account id) and kept in the browser.
 */

import { fixSitePalette, type Brief, type FontChoice, type Palette } from "./kit";
import { FONT_LIBRARY, bodyCandidates, hashString } from "./fonts";
import { archetypeDef, defaultArt, layoutId } from "./archetypes";

/** layout / motion / palette / concept are optional so ledgers written before they existed still load. */
export type StyleFingerprint = { at: number; name: string; archetype: string; display: string; body: string; hue: number; layout?: string | undefined; motion?: string | undefined; palette?: string | undefined; concept?: string | undefined };

const KEY = (uid: string) => `zeros-style-ledger:${uid || "anon"}`;
const KEEP = 24;
/** How far back each dimension of the ledger looks (sites, not days). */
export const GUARD = { fonts: 12, fontsHard: 8, hues: 8, hueGap: 22, layouts: 8, motions: 3, archetypes: 8 } as const;
const RECENT_FONTS = GUARD.fonts;
const RECENT_HUES = GUARD.hues;
const HUE_GAP = GUARD.hueGap;
/** The exact palette identity of a site (background, primary, accent). */
export const paletteSignature = (p: Palette): string => [p.bg, p.primary, p.accent].map((x) => x.toLowerCase()).join("|");

/* ------------------------------------------------------------------ colour helpers */

function hexToRgb(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim()) ?? /^#?([0-9a-f]{3})$/i.exec(hex.trim());
  if (!m) return null;
  const h = m[1]!.length === 3 ? m[1]!.split("").map((c) => c + c).join("") : m[1]!;
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}
export function hsl(hex: string): { h: number; s: number; l: number } | null {
  const rgb = hexToRgb(hex);
  if (!rgb) return null;
  const [r, g, b] = rgb.map((v) => v / 255) as [number, number, number];
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
  if (max === min) return { h: 0, s: 0, l };
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === r ? ((g - b) / d + (g < b ? 6 : 0)) * 60 : max === g ? ((b - r) / d + 2) * 60 : ((r - g) / d + 4) * 60;
  return { h, s, l };
}
export function fromHsl(h: number, s: number, l: number): string {
  h = ((h % 360) + 360) % 360;
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return "#" + [r, g, b].map((v) => Math.round((v + m) * 255).toString(16).padStart(2, "0")).join("");
}
export const hueDistance = (a: number, b: number) => { const d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d; };
const rotate = (hex: string, deg: number) => { const c = hsl(hex); return c && c.s > 0.08 ? fromHsl(c.h + deg, c.s, c.l) : hex; };

/** Default Tailwind blue (blue-500/600 family) or a purple primary with a purple/pink accent: the two banned clichés. */
export function isCliche(p: Palette): string | null {
  const pr = hsl(p.primary), ac = hsl(p.accent);
  if (!pr) return null;
  if (["#3b82f6", "#2563eb", "#1d4ed8", "#60a5fa"].includes(p.primary.toLowerCase()) || (hueDistance(pr.h, 217) < 6 && pr.s > 0.85 && pr.l > 0.45 && pr.l < 0.62)) return "default Tailwind blue";
  if (ac && pr.h >= 255 && pr.h <= 300 && ac.h >= 255 && ac.h <= 335 && pr.s > 0.5 && ac.s > 0.5) return "purple gradient cliché";
  return null;
}

/* ------------------------------------------------------------------ guard */

export type GuardResult = { brief: Brief; changes: string[]; fingerprint: StyleFingerprint };

export function applyUniqueness(brief: Brief, ledger: StyleFingerprint[], now = Date.now()): GuardResult {
  const changes: string[] = [];
  let b: Brief = { ...brief, palette: { ...brief.palette } };

  // 1. clichés
  const cliche = isCliche(b.palette);
  if (cliche) {
    b.palette = fixSitePalette({ ...b.palette, primary: rotate(b.palette.primary, cliche.startsWith("purple") ? 150 : -40), accent: rotate(b.palette.accent, cliche.startsWith("purple") ? 120 : 160) });
    changes.push(`Replaced ${cliche}.`);
  }

  // 1b. layout system and motion pattern must differ from recent sites (the nav/hero variants and motion are free choices inside an archetype)
  {
    const def = archetypeDef(b.archetype);
    let art = b.art && b.art.archetype === b.archetype ? { ...b.art } : defaultArt(b.archetype);
    const recentLayouts = ledger.slice(-GUARD.layouts).map((f) => f.layout).filter((x): x is string => !!x);
    const recentMotions = ledger.slice(-GUARD.motions).map((f) => f.motion).filter((x): x is string => !!x);
    if (recentLayouts.includes(layoutId(b.archetype, art.nav, art.hero))) {
      const fresh = def.navs.flatMap((nav) => def.heroes.map((hero) => ({ nav, hero }))).filter((c) => !recentLayouts.includes(layoutId(b.archetype, c.nav, c.hero)));
      if (fresh.length) {
        const c = fresh[hashString(`${b.name}|${b.industry}|layout`) % fresh.length]!;
        changes.push(`Layout ${art.layout} was used recently; switched to ${layoutId(b.archetype, c.nav, c.hero)}.`);
        art = { ...art, nav: c.nav, hero: c.hero };
      } else changes.push(`Layout ${art.layout} was used recently and ${def.label} has no unused variant left.`);
    }
    if (recentMotions.includes(art.motion) && def.motions.length > 1) {
      const lastMotion = recentMotions[recentMotions.length - 1], fresh = def.motions.filter((m) => !recentMotions.includes(m));
      const pool = fresh.length ? fresh : art.motion === lastMotion ? def.motions.filter((m) => m !== lastMotion) : [];
      if (pool.length) { const m = pool[hashString(`${b.name}|${b.industry}|motion`) % pool.length]!; changes.push(`Motion pattern ${art.motion} was used recently; switched to ${m}.`); art = { ...art, motion: m }; }
    }
    b = { ...b, art: { ...art, layout: layoutId(b.archetype, art.nav, art.hero) } };
  }

  // 2. primary hue must differ from recent sites
  const recentHues = ledger.slice(-RECENT_HUES).map((f) => f.hue).filter((h) => h >= 0);
  const start = hsl(b.palette.primary);
  if (start && start.s > 0.08) {
    let h = start.h, steps = 0;
    const lands = (hh: number): boolean => !!isCliche({ ...b.palette, primary: rotate(b.palette.primary, hh - start.h), accent: rotate(b.palette.accent, hh - start.h) });
    while ((recentHues.some((r) => hueDistance(r, h) < HUE_GAP) || (steps > 0 && lands(h))) && steps < 24) { h += 47; steps++; }
    if (steps) {
      const deg = h - start.h;
      b.palette = fixSitePalette({ ...b.palette, primary: rotate(b.palette.primary, deg), accent: rotate(b.palette.accent, deg) });
      changes.push(`Primary hue moved ${Math.round(deg % 360)}° away from a recent site.`);
    }
  }

  // 3. font families must not repeat recent ones
  const recentFonts = new Set(ledger.slice(-RECENT_FONTS).flatMap((f) => [f.display, f.body]));
  if (b.families && (recentFonts.has(b.families.display) || recentFonts.has(b.families.body))) {
    const before = b.families;
    // Same font category first; when every family there was used recently, the nearest neighbouring category.
    const NEAR: Record<FontChoice, FontChoice[]> = { serif: ["serif", "sans"], sans: ["sans", "humanist"], humanist: ["humanist", "sans"], rounded: ["rounded", "humanist", "sans"], mono: ["mono", "sans"] };
    const pickFrom = (cat: FontChoice, kind: "display" | "body"): string | undefined => {
      const list = kind === "display" ? FONT_LIBRARY[cat] : bodyCandidates(cat === "mono" ? "sans" : cat);
      const seed = hashString(b.name + "|" + b.industry + "|" + kind);
      for (let i = 0; i < list.length; i++) { const f = list[(seed + i) % list.length]!.family; if (!recentFonts.has(f) && f !== (kind === "body" ? display : "")) return f; }
      return undefined;
    };
    let display = recentFonts.has(before.display) ? undefined : before.display;
    for (const cat of NEAR[b.fonts.display]) { if (display) break; display = pickFrom(cat, "display"); }
    let body = recentFonts.has(before.body) && before.body !== display ? undefined : before.body;
    for (const cat of NEAR[b.fonts.body]) { if (body && body !== display) break; body = pickFrom(cat, "body"); }
    // When every family of a category was used within the window, reuse the LEAST recently used one (never the previous site's).
    const lastUse = (f: string): number => { for (let i = ledger.length - 1; i >= 0; i--) if (ledger[i]!.display === f || ledger[i]!.body === f) return i; return -1; };
    const prevSite = new Set(ledger.length ? [ledger[ledger.length - 1]!.display, ledger[ledger.length - 1]!.body] : []);
    const lru = (cats: FontChoice[], kind: "display" | "body", not: string): string | undefined => cats.flatMap((cat) => (kind === "display" ? FONT_LIBRARY[cat] : bodyCandidates(cat === "mono" ? "sans" : cat)).map((f) => f.family)).filter((f) => f !== not && !prevSite.has(f)).sort((x, y) => lastUse(x) - lastUse(y) || (x < y ? -1 : 1))[0];
    if (!display) display = lru(NEAR[b.fonts.display], "display", "");
    if (!body || body === display) body = lru(NEAR[b.fonts.body], "body", display ?? "");
    const families = { display: display ?? before.display, body: body ?? before.body };
    b = { ...b, families };
    if (families.display !== before.display || families.body !== before.body) changes.push(`Fonts changed to ${families.display} / ${families.body} (used recently: ${[before.display, before.body].filter((f) => recentFonts.has(f)).join(", ")}).`);
  }

  const fingerprint: StyleFingerprint = { at: now, name: b.name, archetype: b.archetype, display: b.families?.display ?? b.fonts.display, body: b.families?.body ?? b.fonts.body, hue: hsl(b.palette.primary)?.h ?? -1, layout: b.art?.layout, motion: b.art?.motion, palette: paletteSignature(b.palette), concept: b.art?.concept };
  return { brief: b, changes, fingerprint };
}

/* ------------------------------------------------------------------ storage (browser) */

export function readLedger(uid: string, store: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): StyleFingerprint[] {
  try { const raw = store?.getItem(KEY(uid)); const v = raw ? (JSON.parse(raw) as unknown) : []; return Array.isArray(v) ? (v as StyleFingerprint[]).slice(-KEEP) : []; } catch { return []; }
}
export function recordFingerprint(uid: string, f: StyleFingerprint, store: Pick<Storage, "getItem" | "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage): void {
  try { store?.setItem(KEY(uid), JSON.stringify([...readLedger(uid, store), f].slice(-KEEP))); } catch { /* storage full or blocked */ }
}

/**
 * Art direction for Code mode (spec 4.6 step 2). For every new site Zeros proposes THREE genuinely different concepts, each a full
 * direction (archetype, layout system, motion pattern, palette, type pairing, signature interaction, hero moment), scores them against
 * the subject, anything the person asked for and the person's own style ledger, and builds the strongest. Everything here is
 * deterministic: the same brief, request and ledger always produce the same three concepts, so builds are reproducible and testable.
 */
import { ARCHETYPES, REGISTRY, layoutId, type Archetype, type ArchetypeDef, type ArtDirection, type HeroVariant, type MotionId, type NavVariant } from "./archetypes";
import { fixSitePalette, pickFamilies, type Brief, type Palette } from "./kit";
import { hashString } from "./fonts";
import { GUARD, hsl, hueDistance, paletteSignature, type StyleFingerprint } from "./uniqueness";
import { contrast } from "../video/kit";

export type Concept = {
  id: string;
  name: string;
  archetype: Archetype;
  label: string;
  bigIdea: string;
  nav: NavVariant;
  hero: HeroVariant;
  motion: MotionId;
  layout: string;
  paletteName: string;
  palette: Palette;
  fonts: { display: string; body: string };
  signature: string;
  heroMoment: string;
  score: number;
  reasons: string[];
  /** "model" = the direction the brief itself proposed; "zeros" = an alternative Zeros added. */
  source: "model" | "zeros";
};

export type ArtContext = {
  prompt: string;
  ledger: StyleFingerprint[];
  /** Keep the brief's palette in every concept (the person named colours). */
  lockPalette?: boolean;
  /** "A" | "B" | "C": build this concept instead of the top-scored one. */
  conceptId?: string | undefined;
  /** Varies the seeded tie-breaks; defaults to the brand name and industry. */
  seed?: string;
};

/** Words that mean "I want this look". An explicit ask outweighs subject fit and history. */
export const STYLE_WORDS: Record<Archetype, RegExp> = {
  editorial: /\beditorial\b|\bmagazine[- ]style\b|\bmasthead\b|\bnewspaper\b/i,
  tech: /\bterminal\b|\bhacker\b|\bcommand[- ]?line\b|\bconsole\b/i,
  luxe: /\bcinematic\b|\bdark luxury\b|\bnoir\b|\bopulent\b|\bblack (and|&) gold\b/i,
  bold: /\bbrutalis[mt]?\b|\bneo[- ]?brutal|\bloud poster\b|\braw (look|style|design)\b/i,
  soft: /\bpillowy\b|\bsoft ui\b|\bplayful\b|\bcute\b|\bbubbly\b/i,
  swiss: /\bswiss\b|\bhelvetica\b|\binternational (typographic )?style\b|\bgrid[- ]based\b|\bminimali(st|sm)\b/i,
  kinetic: /\bkinetic\b|\bmega type\b|\bbig(gest)? (type|typography)\b|\bmoving type\b|\btypograph(y|ic)[- ](led|driven|first)\b/i,
  retro: /\bretro\b|\bsynthwave\b|\bvaporwave\b|\boutrun\b|\b80s\b|\by2k\b|\bcyberpunk\b|\bcrt\b/i,
  organic: /\borganic\b|\banalog\b|\bhand[- ]?(made|drawn|crafted)\b|\bpaper\b|\bgrain(y)?\b|\bzine\b|\bcollage\b|\bearthy\b/i,
  stage: /\bproduct (stage|showcase)\b|\bturntable\b|\bspotlight\b|\b3d (product|tilt)\b/i,
  story: /\bscrollytelling\b|\bscroll[- ]driven\b|\bchaptered\b|\blong[- ]?form (story|page)\b/i,
  bento: /\bbento\b|\btile (grid|layout)\b|\bapple[- ]style\b/i,
  webgl: /\bwebgl\b|\bshader\b|\bgenerative\b|\bimmersive\b|\bthree\.?js\b|\bparticles?\b|\b3d background\b/i,
};

/** Hex codes or named brand colours in the request mean the palette is the person's, not Zeros'. */
export const hasExplicitPalette = (prompt: string): boolean => /#[0-9a-f]{3,8}\b|\b(brand|company|logo) colou?rs?\b|\bcolou?r (palette|scheme)\b|\busing? (only )?(black|white|navy|red|green|blue|gold|pink|orange|yellow|teal|purple|cream|beige)( and |, | & )/i.test(prompt);

const jitter = (seed: string, key: string): number => (hashString(`${seed}|${key}`) % 997) / 997;
const isDark = (p: Palette): boolean => contrast(p.bg, "#ffffff") > contrast(p.bg, "#000000");

function scoreOne(def: ArchetypeDef, text: string, ledger: StyleFingerprint[], seed: string): { score: number; reasons: string[] } {
  const reasons: string[] = [];
  let score = 0.5;
  if (def.affinity.test(text)) { score += 3; reasons.push("it suits this kind of subject"); }
  if (STYLE_WORDS[def.id].test(text)) { score += 8; reasons.push("the request asks for this look"); }
  // history: how long ago this direction was last built for this person (least-recently-used wins, so all 13 rotate through)
  const lastAt = ledger.map((f) => f.archetype).lastIndexOf(def.id), age = lastAt === -1 ? -1 : ledger.length - 1 - lastAt;
  if (age === 0) { score -= 6; reasons.push("it was used for the previous site"); }
  else if (age > 0 && age <= 2) { score -= 4; reasons.push("it was used in the last three sites"); }
  else if (age > 2 && age < GUARD.archetypes) { score -= 1.5; reasons.push("it was used recently"); }
  else if (age >= GUARD.archetypes) { score += Math.min(age - GUARD.archetypes + 1, 6) * 0.25; reasons.push("it has not been used for a while"); }
  else if (ledger.length) { score += 1.5; reasons.push("it is new to your sites"); }
  // a direction whose every nav/hero combination is in the recent layouts could only repeat a layout
  const recentLayouts = ledger.slice(-GUARD.layouts).map((f) => f.layout).filter((x): x is string => !!x);
  if (def.navs.every((n) => def.heroes.every((h) => recentLayouts.includes(layoutId(def.id, n, h))))) { score -= 5; reasons.push("every layout of this direction was used recently"); }
  const lastMotion = ledger[ledger.length - 1]?.motion;
  if (lastMotion && def.motions.every((m) => m === lastMotion)) { score -= 5; reasons.push("it could only repeat the previous site's motion pattern"); }
  return { score: score + jitter(`${seed}#${ledger.length}`, def.id) * 1.2, reasons };
}

/** nav/hero variant that is not in the recent layouts (any variant when every one is recent), tie-broken by seed. */
function pickLayout(def: ArchetypeDef, ledger: StyleFingerprint[], seed: string): { nav: NavVariant; hero: HeroVariant; layout: string } {
  const recent = ledger.slice(-GUARD.layouts).map((f) => f.layout).filter((x): x is string => !!x);
  const combos = def.navs.flatMap((nav) => def.heroes.map((hero) => ({ nav, hero, layout: layoutId(def.id, nav, hero) })));
  const fresh = combos.filter((c) => !recent.includes(c.layout)), pool = fresh.length ? fresh : combos;
  return pool[hashString(`${seed}|${def.id}|layout`) % pool.length]!;
}

function pickMotion(def: ArchetypeDef, ledger: StyleFingerprint[], seed: string): MotionId {
  const recent = ledger.slice(-GUARD.motions).map((f) => f.motion).filter((x): x is string => !!x);
  const last = recent[recent.length - 1], fresh = def.motions.filter((m) => !recent.includes(m)), notLast = def.motions.filter((m) => m !== last);
  const pool = fresh.length ? fresh : notLast.length ? notLast : def.motions;
  return pool[hashString(`${seed}|${def.id}|motion`) % pool.length]!;
}

/** The palette whose primary hue is furthest from recent sites (and not an exact repeat), tie-broken by seed. */
function pickPalette(def: ArchetypeDef, ledger: StyleFingerprint[], seed: string, locked: Palette | null): { name: string; palette: Palette } {
  if (locked) return { name: "Your colours", palette: locked };
  const window = ledger.slice(-GUARD.hues), hues = window.map((f) => f.hue).filter((h) => h >= 0), used = new Set(window.map((f) => f.palette).filter((x): x is string => !!x));
  let best = def.palettes[0]!, bestRank = -Infinity;
  for (const cand of def.palettes) {
    const h = hsl(cand.palette.primary)?.h ?? 0, gap = hues.length ? Math.min(...hues.map((r) => hueDistance(r, h))) : 180;
    const rank = (used.has(paletteSignature(cand.palette)) ? -100 : 0) + (gap >= GUARD.hueGap ? 50 : gap) + jitter(seed, def.id + cand.name) * 10;
    if (rank > bestRank) { best = cand; bestRank = rank; }
  }
  return best;
}

/** The curated display/body pair for this archetype that avoids recently used families. */
function pickFonts(def: ArchetypeDef, ledger: StyleFingerprint[], seed: string): { display: string; body: string } {
  const recent = new Set(ledger.slice(-GUARD.fonts).flatMap((f) => [f.display, f.body]));
  const rot = <T,>(list: T[], key: string): T[] => { const k = hashString(`${seed}|${def.id}|${key}`) % list.length; return [...list.slice(k), ...list.slice(0, k)]; };
  const display = rot(def.fonts.displayPicks, "d").find((f) => !recent.has(f)) ?? rot(def.fonts.displayPicks, "d")[0]!;
  const body = rot(def.fonts.bodyPicks, "b").find((f) => !recent.has(f) && f !== display) ?? rot(def.fonts.bodyPicks, "b").find((f) => f !== display) ?? "";
  return pickFamilies(def.fonts.display, def.fonts.body, `${seed}|${def.id}`, display, body);
}

function makeConcept(def: ArchetypeDef, scored: { score: number; reasons: string[] }, ledger: StyleFingerprint[], seed: string, locked: Palette | null): Concept {
  const lay = pickLayout(def, ledger, seed), pal = pickPalette(def, ledger, seed, locked);
  return {
    id: "", name: `${def.codename} / ${pal.name}`, archetype: def.id, label: def.label, bigIdea: def.bigIdea, nav: lay.nav, hero: lay.hero, motion: pickMotion(def, ledger, seed), layout: lay.layout,
    paletteName: pal.name, palette: fixSitePalette(pal.palette), fonts: pickFonts(def, ledger, seed), signature: def.signature, heroMoment: def.heroMoment,
    score: scored.score, reasons: scored.reasons, source: "zeros",
  };
}

/**
 * Three concepts with three different archetypes: the direction the brief itself proposed (it read the request) plus the two best
 * alternatives, chosen so they differ in motion and light/dark as well as in layout. Sorted best first and labelled A, B, C.
 */
export function proposeConcepts(brief: Brief, ctx: ArtContext): Concept[] {
  const text = [brief.industry, brief.name, brief.description, brief.tone, brief.audience, ctx.prompt].filter(Boolean).join(" ");
  const seed = ctx.seed ?? `${brief.name}|${brief.industry}`, locked = ctx.lockPalette ? brief.palette : null;
  const ranked = ARCHETYPES.map((id) => ({ def: REGISTRY[id], ...scoreOne(REGISTRY[id], text, ctx.ledger, seed) }));

  // the brief's own direction keeps its palette and fonts (the model chose them from the request), and gets a small bonus for having read it
  const own = ranked.find((r) => r.def.id === brief.archetype)!;
  const lay = pickLayout(own.def, ctx.ledger, seed);
  const modelConcept: Concept = {
    id: "", name: `${own.def.codename} / brief`, archetype: own.def.id, label: own.def.label, bigIdea: own.def.bigIdea, nav: lay.nav, hero: lay.hero, motion: pickMotion(own.def, ctx.ledger, seed), layout: lay.layout,
    paletteName: "From the brief", palette: brief.palette, fonts: brief.families ?? pickFonts(own.def, ctx.ledger, seed), signature: own.def.signature, heroMoment: own.def.heroMoment,
    score: own.score + 1, reasons: ["it is the direction the brief proposed", ...own.reasons], source: "model",
  };

  const picks: Concept[] = [modelConcept];
  const pool = ranked.filter((r) => r.def.id !== brief.archetype).map((r) => makeConcept(r.def, r, ctx.ledger, seed, locked));
  while (picks.length < 3 && pool.length) {
    // greedy diversity: a candidate loses points for sharing a motion or a light/dark theme with a concept already picked
    let bi = 0, bv = -Infinity;
    pool.forEach((c, i) => { const v = c.score - picks.reduce((a, p) => a + (p.motion === c.motion ? 1.2 : 0) + (isDark(p.palette) === isDark(c.palette) ? 0.8 : 0), 0); if (v > bv) { bv = v; bi = i; } });
    picks.push(pool.splice(bi, 1)[0]!);
  }
  return picks.sort((a, b) => b.score - a.score).map((c, i) => ({ ...c, id: "ABC"[i]! }));
}

/** The requested concept ("A", "B", "C"), else the highest scoring one. */
export function pickConcept(concepts: Concept[], preferred?: string): Concept {
  const want = (preferred ?? "").trim().toUpperCase();
  return concepts.find((c) => c.id === want) ?? [...concepts].sort((a, b) => b.score - a.score)[0]!;
}

export const toArt = (c: Concept): ArtDirection => ({ concept: c.name, archetype: c.archetype, layout: c.layout, nav: c.nav, hero: c.hero, motion: c.motion, bigIdea: c.bigIdea, signature: c.signature, heroMoment: c.heroMoment, paletteName: c.paletteName });

/** Applies a concept to a brief. The brief's own concept only attaches its art direction; an alternative also swaps archetype, palette, type and shape. */
export function applyConcept(brief: Brief, concept: Concept, opts: { lockPalette?: boolean } = {}): Brief {
  const art = toArt(concept);
  if (concept.source === "model" || concept.archetype === brief.archetype) return { ...brief, art };
  const def = REGISTRY[concept.archetype];
  return { ...brief, archetype: concept.archetype, palette: opts.lockPalette ? brief.palette : fixSitePalette(concept.palette), fonts: { display: def.fonts.display, body: def.fonts.body }, families: concept.fonts, radius: def.radius, density: def.density, art };
}

export type ArtDirected = { brief: Brief; concepts: Concept[]; chosen: Concept; notes: string[] };

/** The whole step: propose three, choose one, apply it, and say what happened (the notes land in the README and the build summary). */
export function artDirect(brief: Brief, ctx: ArtContext): ArtDirected {
  const lockPalette = ctx.lockPalette ?? hasExplicitPalette(ctx.prompt);
  const concepts = proposeConcepts(brief, { ...ctx, lockPalette });
  const chosen = pickConcept(concepts, ctx.conceptId);
  const next = applyConcept(brief, chosen, { lockPalette });
  const considered = concepts.map((c) => `${c.id}: ${c.label} (${c.paletteName}, ${c.layout}, ${c.motion})`).join("; ");
  const why = ctx.conceptId && chosen.id === ctx.conceptId.trim().toUpperCase() ? "the concept you asked for" : chosen.reasons.slice(0, 3).join(", ");
  return { brief: next, concepts, chosen, notes: [`Art direction considered ${considered}.`, `Built ${chosen.id}: ${chosen.label}${why ? ` because ${why}` : ""}.`] };
}

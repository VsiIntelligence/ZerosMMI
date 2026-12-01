/**
 * The art-direction library for Code mode. An archetype is a complete visual system, not a colour scheme:
 *   personality tokens (weight, tracking, shape, depth)   ->  buildTokens()
 *   a structural CSS overlay (header, hero, grids, cards)  ->  css/components.css      (archetype-css.ts)
 *   a signature interaction                                ->  js/main.js              (archetype-js.ts)
 *   vetted palettes (AA-checked), open-licence type pairings, nav / hero / motion variants.
 * Layouts and motion patterns are tracked by the Uniqueness Guard, so two sites for one person never share a layout system.
 */
import type { FontChoice, Palette } from "./kit";
import { ARCHETYPE_CSS, FEATURE_TILE_CSS, SHARED_VARIANT_CSS } from "./archetype-css";
import { ARCHETYPE_JS } from "./archetype-js";

export type Archetype = "editorial" | "tech" | "luxe" | "bold" | "soft" | "swiss" | "kinetic" | "retro" | "organic" | "stage" | "story" | "bento" | "webgl";
export const ARCHETYPES: readonly Archetype[] = ["editorial", "tech", "luxe", "bold", "soft", "swiss", "kinetic", "retro", "organic", "stage", "story", "bento", "webgl"];

export type NavVariant = "bar" | "pill" | "center";
export type HeroVariant = "left" | "center" | "split";
/** rise/fade/snap/blur/drift re-time the shared reveal; scrub, skew, flicker, tilt and shader are bound to one archetype. */
export type MotionId = "rise" | "fade" | "snap" | "blur" | "drift" | "scrub" | "skew" | "flicker" | "tilt" | "shader";
export const NAV_VARIANTS: readonly NavVariant[] = ["bar", "pill", "center"];
export const HERO_VARIANTS: readonly HeroVariant[] = ["left", "center", "split"];
export const MOTION_IDS: readonly MotionId[] = ["rise", "fade", "snap", "blur", "drift", "scrub", "skew", "flicker", "tilt", "shader"];

export type Personality = { weight: number; tracking: string; btn: string; eyebrow: string; eyebrowTracking: string; card: string; shadow: (dark: boolean) => string };

export type ArchetypeDef = {
  id: Archetype;
  label: string;
  codename: string;
  bigIdea: string;
  signature: string;
  heroMoment: string;
  fonts: { display: FontChoice; body: FontChoice; displayPicks: string[]; bodyPicks: string[] };
  radius: "sharp" | "soft" | "round";
  density: "airy" | "balanced" | "compact";
  personality: Personality;
  navs: NavVariant[];
  heroes: HeroVariant[];
  motions: MotionId[];
  palettes: { name: string; palette: Palette }[];
  /** the kinds of subject this direction suits (matched against industry, name, description, tone and the request) */
  affinity: RegExp;
};

export type ArtDirection = { concept: string; archetype: Archetype; layout: string; nav: NavVariant; hero: HeroVariant; motion: MotionId; bigIdea: string; signature: string; heroMoment: string; paletteName: string };

const P = (bg: string, surface: string, text: string, muted: string, primary: string, accent: string): Palette => ({ bg, surface, text, muted, primary, accent });

export const REGISTRY: Record<Archetype, ArchetypeDef> = {
  editorial: {
    id: "editorial", label: "Editorial masthead", codename: "Masthead",
    bigIdea: "A printed front page: double rules, italic display type and drop caps make the words the hero.",
    signature: "Italic serif navigation with ink-underline hover, drop caps on long copy", heroMoment: "Left-hung masthead headline over a hairline rule with a serif standfirst",
    fonts: { display: "serif", body: "humanist", displayPicks: ["Fraunces", "Newsreader", "DM Serif Display", "Gloock"], bodyPicks: ["Source Sans 3", "Work Sans"] },
    radius: "sharp", density: "balanced",
    personality: { weight: 700, tracking: "-0.03em", btn: "6px", eyebrow: "uppercase", eyebrowTracking: "0.18em", card: "1px solid var(--color-border)", shadow: () => "none" },
    navs: ["bar", "center"], heroes: ["left", "split"], motions: ["rise", "fade"],
    palettes: [{ name: "Newsprint", palette: P("#faf7f2", "#f0ebe1", "#181510", "#5c5548", "#8c2f1b", "#2a5d6e") }, { name: "Broadsheet Navy", palette: P("#fbfaf7", "#f1eee6", "#14161b", "#565a63", "#1f3a5f", "#a64e1c") }, { name: "Night Edition", palette: P("#14110f", "#1d1914", "#f0eadf", "#b4ab9b", "#e0a458", "#8fb8a8") }],
    affinity: /\b(?:law|legal|attorneys?|notary|publish\w*|magazines?|journal\w*|news\w*|essays?|books?|literary|poet\w*|writers?|think tank|newsletters?|podcasts?|reviews?|academy|library|press)\b/i,
  },
  tech: {
    id: "tech", label: "Terminal grid", codename: "Console",
    bigIdea: "A tool you trust: monospaced labels, glowing grid cards and a blinking prompt say 'built by engineers'.",
    signature: "Prompt-style navigation (./about) and a blinking cursor in the wordmark", heroMoment: "Masked grid with a glowing headline and a command-line eyebrow",
    fonts: { display: "sans", body: "sans", displayPicks: ["Space Grotesk", "Sora", "Schibsted Grotesk"], bodyPicks: ["Manrope", "Hanken Grotesk", "Onest"] },
    radius: "soft", density: "balanced",
    personality: { weight: 780, tracking: "-0.035em", btn: "12px", eyebrow: "uppercase", eyebrowTracking: "0.12em", card: "1px solid color-mix(in srgb, var(--color-primary) 28%, var(--color-border))", shadow: () => "0 0 48px -18px var(--glow)" },
    navs: ["bar", "pill"], heroes: ["left", "split"], motions: ["blur", "rise"],
    palettes: [{ name: "Terminal Mint", palette: P("#0a0f14", "#111922", "#e8f0f7", "#9fb0c0", "#38d6b0", "#ffb84d") }, { name: "Cyan Console", palette: P("#0d1117", "#151b23", "#e6edf3", "#9aa7b4", "#4cc9f0", "#f8348d") }, { name: "Paper Terminal", palette: P("#f6f8fa", "#eaeef2", "#0d1117", "#4b5563", "#0b6e4f", "#a54c08") }],
    affinity: /\b(?:developers?|devs?|apis?|cloud|security|devops|infrastructure|open.?source|cli|databases?|observability|software|engineers?|code|data platform)\b/i,
  },
  luxe: {
    id: "luxe", label: "Cinematic dark luxury", codename: "Noir",
    bigIdea: "A film title sequence for a brand: letterboxed hero, gold hairlines and slow fades make everything feel expensive and unhurried.",
    signature: "Letterbox hero that fades in over 1.6 s, outlined gold buttons that fill on hover", heroMoment: "Centered thin serif headline inside a letterboxed frame with a warm spotlight",
    fonts: { display: "serif", body: "sans", displayPicks: ["Cormorant Garamond", "Bodoni Moda", "Playfair Display", "Instrument Serif"], bodyPicks: ["Manrope", "Hanken Grotesk"] },
    radius: "sharp", density: "airy",
    personality: { weight: 500, tracking: "-0.02em", btn: "2px", eyebrow: "uppercase", eyebrowTracking: "0.34em", card: "1px solid var(--color-border)", shadow: () => "none" },
    navs: ["bar", "center"], heroes: ["center"], motions: ["fade", "blur"],
    palettes: [{ name: "Black & Gold", palette: P("#0d0b09", "#181410", "#f2ebe0", "#b3a898", "#c9a45c", "#e8d9b5") }, { name: "Forest Brass", palette: P("#0b0f0e", "#131a18", "#eef0ea", "#aab3ab", "#b8985a", "#d8cbb0") }, { name: "Ivory Salon", palette: P("#f6f1e8", "#ece5d8", "#1c1812", "#5a5244", "#7a5a1e", "#2b2b2b") }],
    affinity: /\b(?:luxur\w*|jewel\w*|perfume|fragrance|hotels?|resorts?|couture|watch(?:es)?|fine dining|champagne|wine|whisky|private|boutique|real estate|villas?|yachts?|galler\w*|premium|atelier|spa)\b/i,
  },
  bold: {
    id: "bold", label: "Editorial brutalism", codename: "Slab",
    bigIdea: "Raw and loud on purpose: thick rules, hard offset shadows and mono tags give the page a printed-poster bluntness.",
    signature: "Buttons and cards that press into their hard shadow", heroMoment: "Uppercase slab headline with a colour-block highlight on a visible grid",
    fonts: { display: "sans", body: "humanist", displayPicks: ["Archivo", "Bricolage Grotesque", "Unbounded", "Syne"], bodyPicks: ["Work Sans", "Albert Sans"] },
    radius: "sharp", density: "balanced",
    personality: { weight: 900, tracking: "-0.04em", btn: "0px", eyebrow: "uppercase", eyebrowTracking: "0.08em", card: "2px solid var(--color-text)", shadow: () => "6px 6px 0 var(--color-text)" },
    navs: ["bar"], heroes: ["left", "split"], motions: ["snap"],
    palettes: [{ name: "Signal Orange", palette: P("#f1efe7", "#e6e2d6", "#0a0a0a", "#4a4740", "#b53206", "#0a0a0a") }, { name: "Klein Blue", palette: P("#f4f1ea", "#e9e5da", "#0a0a14", "#4b4a55", "#1a1aff", "#b8300b") }, { name: "Acid Green", palette: P("#e9f2e1", "#dce8d1", "#0a1408", "#46523f", "#0a6b2f", "#b43c0b") }],
    affinity: /\b(?:gym|boxing|fitness|crossfit|barber\w*|tattoo\w*|skate\w*|brewery|food truck|punk|protest|zine|cannabis|bootcamp|diy|print\w*|workshop|garage)\b/i,
  },
  soft: {
    id: "soft", label: "Soft & pillowy", codename: "Pillow",
    bigIdea: "Friendly and touchable: blobs that drift, buttons that press in like keys, rounded everything.",
    signature: "Press-in buttons and a drifting blob behind the hero", heroMoment: "Big friendly headline over a slowly morphing colour blob",
    fonts: { display: "rounded", body: "rounded", displayPicks: ["Nunito", "Quicksand", "Baloo 2", "M PLUS Rounded 1c"], bodyPicks: ["Nunito", "Quicksand"] },
    radius: "round", density: "airy",
    personality: { weight: 800, tracking: "-0.025em", btn: "999px", eyebrow: "none", eyebrowTracking: "0.02em", card: "1px solid var(--color-border)", shadow: (d) => (d ? "0 18px 40px -22px rgb(0 0 0 / .6)" : "0 18px 40px -22px rgb(60 40 20 / .22)") },
    navs: ["bar", "pill"], heroes: ["left", "center", "split"], motions: ["drift", "rise"],
    palettes: [{ name: "Peach Pop", palette: P("#fff6ee", "#ffe9d6", "#3b2a22", "#6f5547", "#bc3750", "#b43c0b") }, { name: "Mint Cloud", palette: P("#f0f7f2", "#e0eee4", "#16281d", "#46604e", "#27724c", "#b04a14") }, { name: "Bubblegum", palette: P("#fdf2f8", "#fbe4f0", "#3a1429", "#75445f", "#be185d", "#0d6982") }],
    affinity: /\b(?:kids?|children|pets?|baby|babies|nursery|daycare|toys?|community|family|play\w*|wellbeing|therapy|friendly|cozy|ice cream|candy|cakes?|bakery)\b/i,
  },
  swiss: {
    id: "swiss", label: "Swiss-grid minimal", codename: "Grid",
    bigIdea: "Order as the aesthetic: a visible 12-column grid, hanging oversized grotesk, rules instead of boxes, one signal colour.",
    signature: "Press G to reveal the grid the whole page hangs on", heroMoment: "Left-hung oversized headline with the standfirst dropped into columns 7 to 11",
    fonts: { display: "sans", body: "humanist", displayPicks: ["Hanken Grotesk", "Schibsted Grotesk", "Archivo"], bodyPicks: ["Work Sans", "Albert Sans", "Source Sans 3"] },
    radius: "sharp", density: "airy",
    personality: { weight: 700, tracking: "-0.045em", btn: "0px", eyebrow: "uppercase", eyebrowTracking: "0.14em", card: "0 solid transparent", shadow: () => "none" },
    navs: ["bar", "center"], heroes: ["left"], motions: ["snap", "fade", "rise"],
    palettes: [{ name: "Signal Red", palette: P("#f4f2ee", "#eae7e1", "#111111", "#55524c", "#c1270d", "#111111") }, { name: "Helvetica Green", palette: P("#ffffff", "#f1f1ee", "#0a0a0a", "#52524e", "#006d3b", "#0a0a0a") }, { name: "Black Paper", palette: P("#0e0e0e", "#1a1a1a", "#f2f0ea", "#b0ada4", "#ff5a36", "#f2f0ea") }],
    affinity: /\b(?:fintech|bank\w*|financ\w*|consult\w*|architect\w*|engineer\w*|logistic\w*|institute|research|design studio|agency|think tank|analytics|minimal\w*|b2b|manufactur\w*|accounting|insurance|invest\w*)\b/i,
  },
  kinetic: {
    id: "kinetic", label: "Kinetic typography", codename: "Velocity",
    bigIdea: "Type as the animation: a headline sized to the viewport, marquees that lean into your scroll speed, hard-snapping easing.",
    signature: "Scroll velocity skews the headline and marquee; nav links draw a snap underline", heroMoment: "Viewport-wide uppercase headline filling the first screen with alternating colour words",
    fonts: { display: "sans", body: "sans", displayPicks: ["Unbounded", "Syne", "Bricolage Grotesque", "Archivo"], bodyPicks: ["Manrope", "Onest", "Hanken Grotesk"] },
    radius: "soft", density: "balanced",
    personality: { weight: 900, tracking: "-0.055em", btn: "999px", eyebrow: "uppercase", eyebrowTracking: "0.04em", card: "2px solid var(--color-text)", shadow: () => "none" },
    navs: ["bar", "pill"], heroes: ["left"], motions: ["skew"],
    palettes: [{ name: "Acid Lime", palette: P("#0b0b0c", "#151517", "#f5f3ee", "#b3afa4", "#c6ff3d", "#ff5b2e") }, { name: "Poster Cream", palette: P("#f2f0e6", "#e6e3d6", "#0d0d0d", "#4d4a40", "#b62707", "#0d0d0d") }, { name: "Deep Teal Sun", palette: P("#101820", "#182430", "#f3f6f8", "#aab6c0", "#ffd23f", "#ee6c4d") }],
    affinity: /\b(?:fashion|streetwear|music|festivals?|events?|nightlife|sports?|athlet\w*|launch|youth|energy|record label|dj|gaming|sneakers?|loud|campaign|clubs?|concerts?)\b/i,
  },
  retro: {
    id: "retro", label: "Retro-futurist", codename: "Horizon",
    bigIdea: "The future as imagined in 1985: a sun on the horizon, a grid floor rolling toward you, scanlines and chamfered panels.",
    signature: "Perspective grid floor that scrolls forever, CRT scanlines and a rare flicker", heroMoment: "Centered chromatic-split headline above a sun and an endlessly advancing grid",
    fonts: { display: "mono", body: "sans", displayPicks: ["Space Mono", "JetBrains Mono", "IBM Plex Mono"], bodyPicks: ["Space Grotesk", "Manrope"] },
    radius: "sharp", density: "balanced",
    personality: { weight: 700, tracking: "0.01em", btn: "0px", eyebrow: "uppercase", eyebrowTracking: "0.28em", card: "1px solid var(--color-primary)", shadow: () => "0 0 28px -8px var(--glow)" },
    navs: ["bar", "center"], heroes: ["center"], motions: ["flicker"],
    palettes: [{ name: "Neon Dusk", palette: P("#0d0b14", "#171326", "#f6f1ff", "#b8aed0", "#ff3d9a", "#19e6d3") }, { name: "Phosphor", palette: P("#0a1410", "#11201a", "#e6fff0", "#9cc2ab", "#3dff8b", "#ffb02e") }, { name: "Amber CRT", palette: P("#14100a", "#1e1810", "#fff1d6", "#cdb48a", "#ffb02e", "#ff5f4d") }],
    affinity: /\b(?:games?|gaming|arcade|synth\w*|crypto|web3|futur\w*|space|cyber\w*|robots?|vinyl|radio|retro|sci-?fi|hackers?|pixel|80s|vhs)\b/i,
  },
  organic: {
    id: "organic", label: "Organic / analog", codename: "Paper",
    bigIdea: "Made by hand: paper grain, wobbly blobs, tilted cards, wavy edges and italic labels, like a well-loved zine.",
    signature: "Paper grain over everything, cards that sit slightly crooked, wavy underline on the key word", heroMoment: "Warm serif headline with a hand-drawn wavy underline beside a floating blob",
    fonts: { display: "serif", body: "humanist", displayPicks: ["Fraunces", "Young Serif", "Gloock", "Newsreader"], bodyPicks: ["Figtree", "Mulish", "Albert Sans"] },
    radius: "round", density: "airy",
    personality: { weight: 600, tracking: "-0.015em", btn: "999px", eyebrow: "none", eyebrowTracking: "0em", card: "1px solid color-mix(in srgb, var(--color-text) 16%, transparent)", shadow: (d) => (d ? "4px 5px 0 rgb(0 0 0 / .35)" : "4px 5px 0 rgb(60 40 20 / .12)") },
    navs: ["bar", "center"], heroes: ["left", "split", "center"], motions: ["drift", "fade"],
    palettes: [{ name: "Olive & Terracotta", palette: P("#f5efe3", "#ebe3d2", "#2b2418", "#544a3b", "#56662a", "#a7441b") }, { name: "Clay & Sage", palette: P("#efe8da", "#e3dac7", "#2a2117", "#52483a", "#8a3b2a", "#39614f") }, { name: "Evening Garden", palette: P("#1e1a14", "#28231b", "#f1e9d8", "#bdb29c", "#d98b4a", "#9fba7a") }],
    affinity: /\b(?:bakery|cafe|coffee|tea|food|restaurants?|farm\w*|garden\w*|florist\w*|wellness|yoga|spa|candles?|ceramics?|craft\w*|artisan\w*|handmade|natural|organic|skincare|soap|wedding\w*|pottery|bistro|brew\w*|kitchen|market)\b/i,
  },
  stage: {
    id: "stage", label: "3D product stage", codename: "Stage",
    bigIdea: "The product is on a plinth under a spotlight: glass surfaces, a floor glow and a hero that turns to face your cursor.",
    signature: "Hero object tilts in 3D toward the pointer while the spotlight follows", heroMoment: "Centered headline above a perspective-tilted product panel with a floor glow",
    fonts: { display: "sans", body: "sans", displayPicks: ["Sora", "Outfit", "Red Hat Display", "Plus Jakarta Sans"], bodyPicks: ["Manrope", "Hanken Grotesk"] },
    radius: "soft", density: "airy",
    personality: { weight: 760, tracking: "-0.03em", btn: "14px", eyebrow: "uppercase", eyebrowTracking: "0.22em", card: "1px solid color-mix(in srgb, var(--color-text) 14%, transparent)", shadow: () => "0 30px 50px -28px rgb(0 0 0 / .6)" },
    navs: ["bar", "pill"], heroes: ["center"], motions: ["tilt"],
    palettes: [{ name: "Studio Ember", palette: P("#08090c", "#12141a", "#f4f5f7", "#a7acb7", "#ff7a1a", "#ffd166") }, { name: "Mint Chrome", palette: P("#0c0f0d", "#151b18", "#f1f5f3", "#a9b6af", "#5ee0b0", "#e9edf0") }, { name: "Gallery White", palette: P("#eceef1", "#dfe2e8", "#0e1116", "#4a5160", "#aa3508", "#0d6861") }],
    affinity: /\b(?:products?|hardware|devices?|gadgets?|headphones?|speakers?|watch(?:es)?|cameras?|bikes?|car|ev|wearables?|appliances?|drones?|electronics|furniture|e-?commerce|shop|store|sneakers?)\b/i,
  },
  story: {
    id: "story", label: "Scroll-driven storytelling", codename: "Chapters",
    bigIdea: "A page that reads like a feature article: numbered chapters, a progress rail, headings that stay with you and copy that arrives as you scroll.",
    signature: "A progress rail that fills as the chapters pass; reveals scrubbed by scroll position", heroMoment: "Full-screen opening line, then chapter after chapter with sticky headings",
    fonts: { display: "serif", body: "serif", displayPicks: ["Newsreader", "Literata", "Fraunces", "Instrument Serif"], bodyPicks: ["Literata", "Newsreader"] },
    radius: "sharp", density: "airy",
    personality: { weight: 500, tracking: "-0.025em", btn: "4px", eyebrow: "uppercase", eyebrowTracking: "0.3em", card: "0 solid transparent", shadow: () => "none" },
    navs: ["bar", "center"], heroes: ["left", "center"], motions: ["scrub", "fade"],
    palettes: [{ name: "Archive Paper", palette: P("#f7f3ec", "#ece6da", "#1b1712", "#5a5246", "#a3361f", "#1f4d5c") }, { name: "Lamp Light", palette: P("#121212", "#1c1c1c", "#f3efe6", "#b6b0a2", "#e9a23b", "#7fb7a4") }, { name: "Deep Water", palette: P("#0f1b1a", "#172826", "#eaf2ef", "#a9bdb8", "#f2c14e", "#e07a5f") }],
    affinity: /\b(?:nonprofit|non-profit|charity|ngo|foundation|documentary|museum|history|expedition|portfolio|photograph\w*|film|heritage|education|school|memoir|climate|cause|archive|travel\w*)\b/i,
  },
  bento: {
    id: "bento", label: "Bento mosaic", codename: "Tiles",
    bigIdea: "Everything is a tile: a floating pill nav, a hero set inside its own rounded card, mosaics of mixed-size tiles with calm hover lifts.",
    signature: "Tiles that lift on hover; tinted tiles alternate through every grid", heroMoment: "Headline and media framed as one large rounded tile under a floating nav pill",
    fonts: { display: "sans", body: "humanist", displayPicks: ["Plus Jakarta Sans", "Onest", "Bricolage Grotesque", "Red Hat Display"], bodyPicks: ["Figtree", "Albert Sans"] },
    radius: "round", density: "balanced",
    personality: { weight: 750, tracking: "-0.03em", btn: "999px", eyebrow: "none", eyebrowTracking: "0.01em", card: "1px solid color-mix(in srgb, var(--color-text) 10%, transparent)", shadow: () => "0 1px 0 rgb(255 255 255 / .06) inset" },
    navs: ["pill"], heroes: ["left", "split"], motions: ["rise", "blur"],
    palettes: [{ name: "Calm Teal", palette: P("#f3f4f1", "#e8eae4", "#14161a", "#565b63", "#0f766e", "#a54c08") }, { name: "Night Mint", palette: P("#0f1113", "#181b1f", "#f1f3f5", "#a3aab3", "#5fd6a8", "#ffb454") }, { name: "Warm Clay", palette: P("#f6f1ea", "#ebe4d9", "#1a1714", "#5a534b", "#a7401d", "#2f6f5e") }],
    affinity: /\b(?:saas|apps?|platform|software|productivity|dashboards?|startup|crm|workspace|marketplace|health ?tech|subscription)\b/i,
  },
  webgl: {
    id: "webgl", label: "Experimental WebGL", codename: "Field",
    bigIdea: "A living surface: a fragment-shader field, tinted from the brand's own colours, flows behind the headline and leans toward the cursor.",
    signature: "Real-time shader field that follows the pointer; one still frame under reduced motion", heroMoment: "Left-hung headline over a flowing domain-warped noise field, glass cards below",
    fonts: { display: "sans", body: "sans", displayPicks: ["Space Grotesk", "Syne", "Sora", "Unbounded"], bodyPicks: ["Manrope", "Onest"] },
    radius: "soft", density: "balanced",
    personality: { weight: 700, tracking: "-0.035em", btn: "8px", eyebrow: "uppercase", eyebrowTracking: "0.2em", card: "1px solid color-mix(in srgb, var(--color-primary) 30%, transparent)", shadow: () => "0 0 60px -20px var(--glow)" },
    navs: ["bar", "pill"], heroes: ["left"], motions: ["shader"],
    palettes: [{ name: "Aurora", palette: P("#07080d", "#0f1118", "#f2f4ff", "#aab0c8", "#5ce1c6", "#ff6b9d") }, { name: "Solar", palette: P("#0a0a0a", "#141414", "#f4f4f2", "#b0b0a8", "#ff9d2e", "#3ad1ff") }, { name: "Lab Light", palette: P("#f4f6fb", "#e7ebf4", "#0b1020", "#4a5470", "#0d6982", "#be185d") }],
    affinity: /\b(?:ai|generative|creative studio|immersive|metaverse|experiment\w*|lab|installation|futurist|vr|ar|shader|3d|interactive|digital art|research lab)\b/i,
  },
};

export const isArchetype = (v: unknown): v is Archetype => typeof v === "string" && (ARCHETYPES as readonly string[]).includes(v);
export const archetypeDef = (id: string): ArchetypeDef => REGISTRY[isArchetype(id) ? id : "editorial"];

/** html[data-style|nav|hero|motion] + the layout id the Uniqueness Guard tracks: archetype/nav/hero. */
export const layoutId = (a: Archetype, nav: NavVariant, hero: HeroVariant): string => `${a}/${nav}/${hero}`;

export function defaultArt(id: Archetype): ArtDirection {
  const d = archetypeDef(id), nav = d.navs[0]!, hero = d.heroes[0]!, pal = d.palettes[0]!;
  return { concept: `${d.codename} / ${pal.name}`, archetype: d.id, layout: layoutId(d.id, nav, hero), nav, hero, motion: d.motions[0]!, bigIdea: d.bigIdea, signature: d.signature, heroMoment: d.heroMoment, paletteName: pal.name };
}

/** The CSS appended to css/components.css for this archetype: shared variants first, then the archetype's own overlay (it wins ties). */
export function archetypeCss(id: Archetype): string {
  return `\n/* ---- art direction: ${archetypeDef(id).label} (${id}) ---- */\n${SHARED_VARIANT_CSS}\n${ARCHETYPE_CSS[id] ?? ""}\n${FEATURE_TILE_CSS}\n`;
}

/** The runtime module for this archetype's signature interaction ("" when it has none). */
export function archetypeJs(id: Archetype): string {
  return ARCHETYPE_JS[id] ?? "";
}

/**
 * Open-license web fonts for generated sites. Every family is on Google Fonts under the SIL Open Font License 1.1
 * (free for commercial use, embedding allowed). Each spec was checked to resolve on fonts.googleapis.com/css2.
 * Inter and Roboto are deliberately absent: they are the most common defaults and make sites look templated.
 */

import type { FontChoice } from "./kit";

export type WebFont = { family: string; spec: string; fallback: string; display?: boolean };

const SERIF_FB = `Georgia, "Times New Roman", serif`;
const SANS_FB = `system-ui, -apple-system, "Segoe UI", Arial, sans-serif`;
const MONO_FB = `ui-monospace, Menlo, Consolas, monospace`;

export const FONT_LIBRARY: Record<FontChoice, WebFont[]> = {
  serif: [
    { family: "Fraunces", spec: "Fraunces:wght@400;600;700;800", fallback: SERIF_FB },
    { family: "Newsreader", spec: "Newsreader:wght@400;600;700;800", fallback: SERIF_FB },
    { family: "Playfair Display", spec: "Playfair+Display:wght@400;600;700;800", fallback: SERIF_FB, display: true },
    { family: "Cormorant Garamond", spec: "Cormorant+Garamond:wght@400;600;700", fallback: SERIF_FB, display: true },
    { family: "Literata", spec: "Literata:wght@400;600;700;800", fallback: SERIF_FB },
    { family: "Bodoni Moda", spec: "Bodoni+Moda:wght@400;600;700;800", fallback: SERIF_FB, display: true },
    { family: "Instrument Serif", spec: "Instrument+Serif", fallback: SERIF_FB, display: true },
    { family: "DM Serif Display", spec: "DM+Serif+Display", fallback: SERIF_FB, display: true },
    { family: "Young Serif", spec: "Young+Serif", fallback: SERIF_FB, display: true },
    { family: "Gloock", spec: "Gloock", fallback: SERIF_FB, display: true },
  ],
  sans: [
    { family: "Manrope", spec: "Manrope:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Space Grotesk", spec: "Space+Grotesk:wght@400;600;700", fallback: SANS_FB },
    { family: "Plus Jakarta Sans", spec: "Plus+Jakarta+Sans:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Sora", spec: "Sora:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Schibsted Grotesk", spec: "Schibsted+Grotesk:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Hanken Grotesk", spec: "Hanken+Grotesk:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Onest", spec: "Onest:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Bricolage Grotesque", spec: "Bricolage+Grotesque:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Syne", spec: "Syne:wght@400;600;700;800", fallback: SANS_FB, display: true },
    { family: "Unbounded", spec: "Unbounded:wght@400;600;700;800", fallback: SANS_FB, display: true },
    { family: "Archivo", spec: "Archivo:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Epilogue", spec: "Epilogue:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Red Hat Display", spec: "Red+Hat+Display:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Outfit", spec: "Outfit:wght@400;600;700;800", fallback: SANS_FB },
  ],
  humanist: [
    { family: "Source Sans 3", spec: "Source+Sans+3:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Figtree", spec: "Figtree:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Work Sans", spec: "Work+Sans:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Mulish", spec: "Mulish:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Lexend", spec: "Lexend:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Albert Sans", spec: "Albert+Sans:wght@400;600;700;800", fallback: SANS_FB },
  ],
  rounded: [
    { family: "Nunito", spec: "Nunito:wght@400;600;700;800", fallback: SANS_FB },
    { family: "Quicksand", spec: "Quicksand:wght@400;600;700", fallback: SANS_FB },
    { family: "Baloo 2", spec: "Baloo+2:wght@400;600;700;800", fallback: SANS_FB },
    { family: "M PLUS Rounded 1c", spec: "M+PLUS+Rounded+1c:wght@400;700;800", fallback: SANS_FB },
    { family: "Varela Round", spec: "Varela+Round", fallback: SANS_FB, display: true },
  ],
  mono: [
    { family: "JetBrains Mono", spec: "JetBrains+Mono:wght@400;600;700;800", fallback: MONO_FB },
    { family: "IBM Plex Mono", spec: "IBM+Plex+Mono:wght@400;600;700", fallback: MONO_FB },
    { family: "Space Mono", spec: "Space+Mono:wght@400;700", fallback: MONO_FB },
    { family: "DM Mono", spec: "DM+Mono:wght@400;500", fallback: MONO_FB },
  ],
};

/** Body text needs real weights: fonts flagged display-only are never used for body copy. */
export const bodyCandidates = (c: FontChoice): WebFont[] => FONT_LIBRARY[c].filter((f) => !f.display);

export function findFont(family: string): WebFont | undefined {
  for (const list of Object.values(FONT_LIBRARY)) { const f = list.find((x) => x.family === family); if (f) return f; }
  return undefined;
}

export const stackOf = (f: WebFont): string => `"${f.family}", ${f.fallback}`;

export function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}

/** Google Fonts stylesheet URL for the families a site uses (display=swap so text is never invisible). */
export function googleFontsHref(families: string[]): string {
  const specs = [...new Set(families)].map((f) => findFont(f)?.spec).filter((s): s is string => !!s);
  return specs.length ? `https://fonts.googleapis.com/css2?${specs.map((s) => `family=${s}`).join("&")}&display=swap` : "";
}

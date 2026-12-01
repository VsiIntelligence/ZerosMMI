/**
 * Structural CSS for each art-direction archetype. These are appended to css/components.css and re-style the shared component
 * vocabulary (header, hero, cards, bento, marquee, footer...) so each archetype is a different LAYOUT SYSTEM, not just a different
 * colour and weight. Every rule is scoped by html[data-style="<id>"]; "&" below stands for that selector.
 *
 * Rules of the house: tokens only (colours come from var(--color-*)), no !important (the site linter caps it), animation only on
 * transform / opacity / filter, and anything that moves sits behind prefers-reduced-motion: no-preference.
 */

const sc = (id: string, css: string): string => css.replace(/&/g, `html[data-style="${id}"]`).trim();

const svgUri = (svg: string): string => `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
const GRAIN = svgUri(`<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n' x='0' y='0'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .25 0 0 0 0 .2 0 0 0 0 .15 0 0 0 .6 0'/></filter><rect width='100%' height='100%' filter='url(#n)'/></svg>`);
const WAVE = svgUri(`<svg xmlns='http://www.w3.org/2000/svg' width='80' height='14' viewBox='0 0 80 14'><path d='M0 14V7Q10 0 20 7T40 7T60 7T80 7V14Z' fill='black'/></svg>`);

/** Nav, hero and motion variants shared by every archetype (html[data-nav], html[data-hero], html[data-motion]). */
export const SHARED_VARIANT_CSS = `/* ---- layout variants: html[data-nav], html[data-hero]; motion variants: html[data-motion] ---- */
html[data-nav="pill"] .site-header { background: transparent; border-bottom-color: transparent; -webkit-backdrop-filter: none; backdrop-filter: none; box-shadow: none; top: var(--space-3); }
html[data-nav="pill"] .site-header.is-scrolled { box-shadow: none; border-bottom-color: transparent; }
html[data-nav="pill"] .site-header__bar { margin-top: var(--space-3); padding-inline: var(--space-4); border: 1px solid var(--color-border); border-radius: 999px; background: color-mix(in srgb, var(--color-surface) 86%, transparent); -webkit-backdrop-filter: saturate(160%) blur(14px); backdrop-filter: saturate(160%) blur(14px); box-shadow: var(--shadow-md); }
html[data-nav="center"] { --header-h: 6.5rem; }
html[data-nav="center"] .site-header__bar { position: relative; flex-direction: column; justify-content: center; gap: var(--space-1); padding-block: var(--space-3); }
html[data-nav="center"] .site-header__tools { position: absolute; right: 0; top: 50%; transform: translateY(-50%); }
html[data-nav="center"] .site-nav { justify-content: center; }
@media (max-width: 52rem) {
  html[data-nav="center"] { --header-h: 4.25rem; }
  html[data-nav="center"] .site-header__bar { flex-direction: row; justify-content: space-between; padding-block: 0; }
  html[data-nav="center"] .site-header__tools { position: static; transform: none; }
}
html[data-hero="left"] .hero--center .container { text-align: left; }
html[data-hero="left"] .hero--center .hero__title, html[data-hero="left"] .hero--center .hero__lead { margin-inline: 0; }
html[data-hero="left"] .hero--center .hero__actions { justify-content: flex-start; }
html[data-hero="center"] .hero .container { text-align: center; }
html[data-hero="center"] .hero__title, html[data-hero="center"] .hero__lead { margin-inline: auto; }
html[data-hero="center"] .hero__actions { justify-content: center; }
html[data-hero="center"] .hero .split { justify-items: center; }
html[data-hero="split"] .hero > .container:not(.split) { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr); gap: var(--space-7); align-items: center; }
html[data-hero="split"] .hero > .container:not(.split) > .hero__media { grid-column: 2; grid-row: 1 / span 4; }
html[data-hero="split"] .hero > .container:not(.split) > :not(.hero__media) { grid-column: 1; }
@media (max-width: 52rem) {
  html[data-hero="split"] .hero > .container:not(.split) { grid-template-columns: minmax(0, 1fr); }
  html[data-hero="split"] .hero > .container:not(.split) > .hero__media { grid-column: 1; grid-row: auto; }
}
html[data-style] .hero__title, html[data-style] .section__head h2, html[data-style] .cta-band__title { overflow-wrap: anywhere; }
@media (prefers-reduced-motion: no-preference) {
  html.js[data-motion="fade"] { --dur-slow: 1200ms; }
  html.js[data-motion="fade"] .reveal { transform: none; }
  html.js[data-motion="snap"] { --dur-slow: 260ms; --ease: cubic-bezier(0.9, 0, 0.1, 1); }
  html.js[data-motion="snap"] .reveal { transform: translateX(-14px); }
  html.js[data-motion="blur"] .reveal { transform: scale(0.98); filter: blur(10px); transition: opacity var(--dur-slow) var(--ease), transform var(--dur-slow) var(--ease), filter var(--dur-slow) var(--ease); }
  html.js[data-motion="drift"] { --dur-slow: 1000ms; }
  html.js[data-motion="drift"] .reveal { transform: translateY(26px) rotate(0.5deg); }
  html.js[data-motion] .reveal.is-visible { opacity: 1; transform: none; filter: none; }
}`;

/**
 * Appended AFTER every overlay: the feature tile is a coloured tile with its own ink. Overlays restyle .card / .bento__item
 * backgrounds, so this puts the feature tile (and its icon) back on the brand colour with the matching ink, in every direction.
 */
export const FEATURE_TILE_CSS = `html[data-style] .bento__item.bento__item--feature { background: var(--color-primary); color: var(--color-on-primary); border-color: transparent; }
html[data-style] .bento__item--feature .card__title, html[data-style] .bento__item--feature .card__text, html[data-style] .bento__item--feature p { color: inherit; }
html[data-style] .bento__item--feature .card__icon { background: color-mix(in srgb, var(--color-on-primary) 16%, transparent); color: inherit; border-color: transparent; }`;

export const ARCHETYPE_CSS: Record<string, string> = {
  /* ------------------------------------------------------------------------------------------------ editorial: masthead */
  editorial: sc("editorial", `/* editorial: masthead, hairline rules, italic display, drop caps */
& { --container: 70rem; }
& .site-header { border-bottom: 3px double var(--color-text); }
& .brand { font-weight: 700; font-style: italic; letter-spacing: -0.02em; }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-radius: 0; background: none; font-family: var(--font-display); font-style: italic; font-weight: 500; font-size: var(--text-base); border-bottom: 1px solid transparent; }
& .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-bottom-color: var(--color-text); color: var(--color-text); }
& .hero { padding-block: calc(var(--section-y) * 0.7) calc(var(--section-y) * 0.8); border-bottom: 1px solid var(--color-text); }
& .hero::before, & .hero--mesh::after, & .hero__grid { display: none; }
& .hero .hero__title { font-size: clamp(2.6rem, 1rem + 5.2vw, 6rem); line-height: 0.98; letter-spacing: -0.035em; max-width: 14ch; }
& .hero__title .text-gradient { background: none; color: var(--color-primary); -webkit-text-fill-color: currentColor; font-style: italic; }
& .hero__lead { font-family: var(--font-display); font-size: var(--text-xl); line-height: 1.45; color: var(--color-text); max-width: 34rem; }
& .hero__eyebrow, & .eyebrow { border-top: 2px solid var(--color-text); padding-top: 0.5rem; color: var(--color-text); }
& .section__head { border-top: 1px solid var(--color-text); padding-top: var(--space-5); max-width: none; }
& .section__head h2 { max-width: 20ch; }
& .card, & .section--alt .card { background: transparent; border: 0; border-top: 1px solid var(--color-text); border-radius: 0; box-shadow: none; padding: var(--space-5) 0 0; }
& .card--hover:hover { transform: none; box-shadow: none; border-top-color: var(--color-primary); }
& .card__icon { background: none; padding: 0; width: auto; height: auto; place-items: start; color: var(--color-primary); }
& .prose > p:first-of-type::first-letter { float: left; font-family: var(--font-display); font-size: 4.6em; line-height: 0.78; padding: 0.06em 0.1em 0 0; color: var(--color-primary); font-weight: 700; }
& .btn { border-radius: 0; font-family: var(--font-display); font-style: italic; }
& .quote { border-radius: 0; border: 0; border-left: 4px solid var(--color-primary); background: none; padding-left: var(--space-6); }
& .cta-band { border-radius: 0; background: var(--color-text); color: var(--color-bg); }
& .site-footer { background: none; border-top: 3px double var(--color-text); }`),

  /* ------------------------------------------------------------------------------------------------ tech: terminal grid */
  tech: sc("tech", `/* tech: terminal chrome, mono labels, glowing grid cards */
& .site-header { border-bottom: 1px solid color-mix(in srgb, var(--color-primary) 40%, var(--color-border)); }
& .brand { font-family: var(--font-mono); font-weight: 700; letter-spacing: -0.02em; }
& .brand::after { content: "_"; color: var(--color-primary); animation: x-blink 1.1s steps(2) infinite; }
& .site-nav__link { font-family: var(--font-mono); font-size: var(--text-xs); text-transform: lowercase; border-radius: 6px; }
& .site-nav__link::before { content: "./"; color: var(--color-primary); }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-mono); text-transform: none; letter-spacing: 0; padding: 0.25rem 0.6rem; border: 1px solid color-mix(in srgb, var(--color-primary) 45%, transparent); border-radius: 6px; }
& .hero__eyebrow::before, & .eyebrow::before { content: "$ "; opacity: 0.7; }
& .hero__grid { opacity: 0.6; background-size: 3rem 3rem; -webkit-mask-image: radial-gradient(70% 70% at 50% 40%, #000, transparent); mask-image: radial-gradient(70% 70% at 50% 40%, #000, transparent); }
& .hero .hero__title { letter-spacing: -0.04em; }
& .card, & .bento__item { border-radius: 10px; background: linear-gradient(180deg, color-mix(in srgb, var(--color-primary) 6%, var(--color-surface-2)), var(--color-surface-2)); }
& .card__icon { border-radius: 8px; border: 1px solid color-mix(in srgb, var(--color-primary) 40%, transparent); }
& .step::before, & .stat__value { font-family: var(--font-mono); }
& .stat { border-left: 0; border-top: 2px solid var(--color-primary); background: color-mix(in srgb, var(--color-primary) 5%, transparent); }
& .marquee__item { font-family: var(--font-mono); font-size: var(--text-xl); text-transform: lowercase; }
@keyframes x-blink { 50% { opacity: 0; } }`),

  /* ------------------------------------------------------------------------------------------------ luxe: cinematic dark luxury */
  luxe: sc("luxe", `/* luxe: cinematic letterboxed hero, wide-tracked small caps, gold hairlines, slow fades */
& { --dur-slow: 1200ms; --ease: cubic-bezier(0.16, 0.84, 0.3, 1); --container: 74rem; }
& .site-header { background: transparent; border-bottom: 1px solid color-mix(in srgb, var(--color-primary) 35%, transparent); }
& .site-header.is-scrolled { background: color-mix(in srgb, var(--color-bg) 88%, transparent); }
& .brand { font-weight: 500; letter-spacing: 0.32em; text-transform: uppercase; font-size: var(--text-sm); }
& .brand__mark { width: 1.4rem; height: 1.4rem; border-radius: 50%; background: none; border: 1px solid var(--color-primary); }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-radius: 0; background: none; text-transform: uppercase; letter-spacing: 0.24em; font-size: 0.72rem; font-weight: 500; }
& .site-nav__link:hover, & .site-nav__link[aria-current="page"] { color: var(--color-primary); }
& .hero { min-height: min(92svh, 60rem); display: grid; align-content: center; text-align: center; padding-block: calc(var(--section-y) * 0.8); background: var(--color-surface); border-block: clamp(1.25rem, 4.5vh, 3rem) solid var(--color-bg); }
& .hero::before { inset: 0; width: auto; aspect-ratio: auto; background: radial-gradient(ellipse 70% 60% at 50% 38%, color-mix(in srgb, var(--color-primary) 22%, transparent), transparent 70%); }
& .hero .hero__title { font-weight: 500; letter-spacing: 0.02em; font-size: clamp(2.6rem, 1rem + 6.4vw, 6.4rem); line-height: 1.04; max-width: 16ch; margin-inline: auto; }
& .hero__lead { letter-spacing: 0.02em; max-width: 34rem; margin-inline: auto; }
& .hero .split { grid-template-columns: minmax(0, 1fr); justify-items: center; }
& .hero__media { width: min(100%, 60rem); max-width: none; aspect-ratio: 21 / 9; border-radius: 0; border: 1px solid color-mix(in srgb, var(--color-primary) 40%, transparent); box-shadow: none; margin-top: var(--space-6); }
& .hero__actions { justify-content: center; }
& .eyebrow, & .hero__eyebrow { letter-spacing: 0.34em; color: var(--color-primary); }
& .section__head::after { content: ""; width: 3.5rem; height: 1px; background: var(--color-primary); margin-top: var(--space-3); }
& .section__head.center::after { margin-inline: auto; }
& .card, & .bento__item, & .section--alt .card { border-radius: 0; background: linear-gradient(180deg, color-mix(in srgb, var(--color-text) 4%, var(--color-surface-2)), var(--color-surface-2)); border: 1px solid color-mix(in srgb, var(--color-primary) 30%, transparent); box-shadow: none; padding: var(--space-7) var(--space-6); }
& .card__icon { background: none; color: var(--color-primary); border: 1px solid color-mix(in srgb, var(--color-primary) 40%, transparent); border-radius: 50%; }
& .card__title { font-weight: 500; letter-spacing: 0.02em; font-size: var(--text-xl); }
& .btn { border-radius: 0; letter-spacing: 0.2em; text-transform: uppercase; font-size: 0.74rem; font-weight: 500; }
& .btn--primary { background: transparent; color: var(--color-primary); border-color: var(--color-primary); box-shadow: none; }
& .btn--primary:hover { background: var(--color-primary); color: var(--color-on-primary); }
& .site-footer { background: none; border-top: 1px solid color-mix(in srgb, var(--color-primary) 35%, transparent); }
@media (max-width: 52rem) { & .brand { letter-spacing: 0.16em; font-size: 0.72rem; } }
@media (prefers-reduced-motion: no-preference) {
  & .hero > .container { animation: x-lux-in 1.6s var(--ease) both; }
  @keyframes x-lux-in { from { opacity: 0; filter: blur(8px); transform: translateY(14px); } to { opacity: 1; filter: none; transform: none; } }
}`),

  /* ------------------------------------------------------------------------------------------------ bold: editorial brutalist */
  bold: sc("bold", `/* bold: editorial brutalism. Thick rules, hard offset shadows, mono tags, colour blocks */
& { --ease: cubic-bezier(0.2, 0, 0, 1); --dur: 140ms; --dur-slow: 320ms; }
& .site-header { background: var(--color-bg); -webkit-backdrop-filter: none; backdrop-filter: none; border-bottom: 3px solid var(--color-text); }
& .brand { text-transform: uppercase; font-weight: 900; letter-spacing: -0.03em; }
& .brand__mark { border-radius: 0; border: 3px solid var(--color-text); background: var(--color-primary); box-shadow: 3px 3px 0 var(--color-text); }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-radius: 0; text-transform: uppercase; font-weight: 800; font-size: var(--text-xs); letter-spacing: 0.06em; }
& .site-nav__link:hover, & .site-nav__link[aria-current="page"] { background: var(--color-text); color: var(--color-bg); }
& .hero { border-bottom: 3px solid var(--color-text); padding-block: calc(var(--section-y) * 0.75); }
& .hero::before, & .hero--mesh::after { display: none; }
& .hero__grid { opacity: 1; background-size: 2.5rem 2.5rem; }
& .hero .hero__title { font-size: clamp(2.6rem, 1rem + 5vw, 7rem); line-height: 0.88; letter-spacing: -0.055em; text-transform: uppercase; max-width: 12ch; }
& .hero__title .text-gradient { background: var(--color-primary); -webkit-background-clip: border-box; background-clip: border-box; color: var(--color-on-primary); -webkit-text-fill-color: currentColor; padding: 0 0.12em; }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-mono); background: var(--color-text); color: var(--color-bg); padding: 0.3rem 0.6rem; letter-spacing: 0.06em; }
& .btn { border: 3px solid var(--color-text); border-radius: 0; text-transform: uppercase; font-weight: 900; letter-spacing: 0.03em; box-shadow: 5px 5px 0 var(--color-text); }
& .btn:hover { transform: translate(-2px, -2px); box-shadow: 7px 7px 0 var(--color-text); }
& .btn:active { transform: translate(5px, 5px); box-shadow: 0 0 0 var(--color-text); }
& .card, & .section--alt .card, & .bento__item, & .plan, & .quote, & .faq details { border: 3px solid var(--color-text); border-radius: 0; box-shadow: 6px 6px 0 var(--color-text); background: var(--color-bg); }
& .section--alt { background: var(--color-surface); border-block: 3px solid var(--color-text); }
& .card--hover:hover, & .bento__item:hover { transform: translate(-3px, -3px); box-shadow: 9px 9px 0 var(--color-text); border-color: var(--color-text); }
& .bento__item--feature { background: var(--color-primary); }
& .card__icon { border-radius: 0; background: var(--color-primary); color: var(--color-on-primary); border: 3px solid var(--color-text); }
& .stat { border: 3px solid var(--color-text); background: var(--color-bg); }
& .marquee { border-block: 3px solid var(--color-text); background: var(--color-primary); -webkit-mask-image: none; mask-image: none; }
& .marquee__item { color: var(--color-on-primary); text-transform: uppercase; font-weight: 900; }
& .marquee__item::after { background: var(--color-on-primary); border-radius: 0; }
& .cta-band { border: 3px solid var(--color-text); border-radius: 0; background: var(--color-primary); box-shadow: 8px 8px 0 var(--color-text); }
& .site-footer { background: var(--color-bg); border-top: 3px solid var(--color-text); }`),

  /* ------------------------------------------------------------------------------------------------ soft: pillowy */
  soft: sc("soft", `/* soft: pillowy shapes, drifting blobs, press-in buttons, rounded sections */
& { --ease: cubic-bezier(0.34, 1.3, 0.5, 1); --dur-slow: 900ms; }
& .brand__mark { border-radius: 50% 50% 50% 12%; }
& .site-nav__link { font-weight: 700; padding-inline: var(--space-4); }
& .hero::before { border-radius: 58% 42% 55% 45% / 48% 55% 45% 52%; animation: x-blob 14s ease-in-out infinite alternate; }
& .hero__lead { font-size: var(--text-xl); }
& .hero__eyebrow, & .eyebrow { text-transform: none; letter-spacing: 0; padding: 0.35rem 0.9rem; border-radius: 999px; background: color-mix(in srgb, var(--color-accent) 22%, transparent); color: var(--color-text); font-size: var(--text-sm); font-weight: 700; }
& .card, & .section--alt .card, & .bento__item, & .plan, & .quote { border-radius: 28px; border-color: transparent; background: var(--color-surface-2); }
& .section--alt .card { background: var(--color-surface); }
& .card__icon { border-radius: 50%; width: 3.4rem; height: 3.4rem; }
& .btn--primary { box-shadow: 0 5px 0 color-mix(in srgb, var(--color-primary-hover) 70%, #000); }
& .btn--primary:active { transform: translateY(4px); box-shadow: 0 1px 0 color-mix(in srgb, var(--color-primary-hover) 70%, #000); }
& .section--alt { border-radius: clamp(24px, 4vw, 56px); margin-inline: clamp(0.5rem, 2vw, 1.5rem); }
& .cta-band, & .media { border-radius: clamp(28px, 4vw, 44px); }
& .faq details { border-radius: 22px; }
& .badge, & .pill { transform: rotate(-2deg); }
& .site-footer { border-radius: clamp(28px, 4vw, 44px) clamp(28px, 4vw, 44px) 0 0; }
@keyframes x-blob { to { border-radius: 40% 60% 42% 58% / 55% 40% 60% 45%; transform: translate(-3%, 4%) rotate(8deg); } }`),

  /* ------------------------------------------------------------------------------------------------ swiss: rule grid */
  swiss: sc("swiss", `/* swiss: a visible 12-column grid, hanging oversized grotesk, rules instead of boxes, numbered sections */
& { --container: 78rem; --ease: cubic-bezier(0.2, 0, 0, 1); --dur: 220ms; --dur-slow: 420ms; }
& main { counter-reset: sec; }
& .site-header { background: var(--color-bg); -webkit-backdrop-filter: none; backdrop-filter: none; border-bottom: 1px solid var(--color-text); }
& .brand { font-weight: 700; letter-spacing: -0.01em; }
& .brand__mark { border-radius: 0; width: 0.9rem; height: 0.9rem; background: var(--color-primary); }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-radius: 0; background: none; text-transform: uppercase; letter-spacing: 0.08em; font-size: var(--text-xs); font-weight: 600; }
& .site-nav__link:hover { color: var(--color-primary); }
& .site-nav__link[aria-current="page"]::before { content: ""; width: 0.45rem; height: 0.45rem; background: var(--color-primary); margin-right: 0.5rem; }
& .hero { padding-block: calc(var(--section-y) * 0.8) var(--section-y); border-bottom: 1px solid var(--color-text); }
& .hero::before, & .hero--mesh::after { display: none; }
& .hero__grid { inset: 0 0 0 0; width: min(100% - 2 * var(--space-5), var(--container)); margin-inline: auto; opacity: 1; background-image: repeating-linear-gradient(90deg, var(--color-border) 0, var(--color-border) 1px, transparent 1px, transparent calc(100% / 12)); background-size: 100% 100%; border-right: 1px solid var(--color-border); -webkit-mask-image: none; mask-image: none; }
& .hero .hero__title { font-size: clamp(2.8rem, 1rem + 6.4vw, 7.5rem); line-height: 0.92; letter-spacing: -0.045em; max-width: 11ch; text-align: left; margin-inline: 0; }
& .hero__lead { max-width: 28rem; margin-left: calc(100% / 12 * 6); margin-inline-end: 0; }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-mono); letter-spacing: 0.1em; color: var(--color-text); }
& .section + .section { border-top: 1px solid var(--color-text); }
& .section__head { counter-increment: sec; max-width: none; grid-template-columns: minmax(0, 3fr) minmax(0, 9fr); align-items: start; }
& .section__head::before { content: counter(sec, decimal-leading-zero) " /"; font-family: var(--font-mono); font-size: var(--text-sm); color: var(--color-muted); grid-row: 1 / span 3; }
& .section__head > * { grid-column: 2; }
& .section__head h2 { max-width: 18ch; }
& .card, & .section--alt .card { background: none; border: 0; border-top: 1px solid var(--color-text); border-radius: 0; box-shadow: none; padding: var(--space-5) 0 0; }
& .card--hover:hover { transform: none; box-shadow: none; border-top-color: var(--color-primary); }
& .tilt { transform: none; }
& .card__icon { background: none; padding: 0; width: auto; height: auto; place-items: start; color: var(--color-primary); }
& .btn { border-radius: 0; text-transform: uppercase; letter-spacing: 0.08em; font-size: var(--text-xs); }
& .btn--primary { box-shadow: none; }
& .btn--primary:hover { background: var(--color-text); color: var(--color-bg); }
& .bento { gap: 0; border: 1px solid var(--color-text); }
& .bento__item { border-radius: 0; border: 0; border-right: 1px solid var(--color-text); border-bottom: 1px solid var(--color-text); background: var(--color-bg); }
& .bento__item--feature { background: var(--color-text); color: var(--color-bg); }
& .bento__item--feature .card__icon { color: var(--color-bg); }
& .marquee { border-block: 1px solid var(--color-text); -webkit-mask-image: none; mask-image: none; }
& .marquee__item { font-size: var(--text-lg); text-transform: uppercase; letter-spacing: 0.08em; }
& .marquee__item::after { border-radius: 0; width: 0.5rem; height: 0.5rem; }
& .cta-band { border-radius: 0; background: var(--color-text); color: var(--color-bg); }
& .site-footer { background: none; border-top: 1px solid var(--color-text); }
&.show-grid .hero__grid { background-image: repeating-linear-gradient(90deg, var(--color-primary) 0, var(--color-primary) 1px, transparent 1px, transparent calc(100% / 12)); }
@media (max-width: 52rem) {
  & .hero__lead { margin-left: 0; }
  & .section__head { grid-template-columns: minmax(0, 1fr); }
  & .section__head::before { grid-row: auto; }
  & .section__head > * { grid-column: 1; }
}`),

  /* ------------------------------------------------------------------------------------------------ kinetic: mega type */
  kinetic: sc("kinetic", `/* kinetic: viewport-scaled mega type, hard-snapping easing, loud marquees, scroll-velocity skew */
& { --ease: cubic-bezier(0.7, 0, 0.2, 1); --dur: 260ms; --dur-slow: 640ms; }
& .site-header { border-bottom: 2px solid var(--color-text); }
& .brand { text-transform: uppercase; font-weight: 900; letter-spacing: -0.03em; }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { border-radius: 0; background: none; text-transform: uppercase; font-weight: 800; letter-spacing: 0.02em; background-image: linear-gradient(var(--color-primary), var(--color-primary)); background-repeat: no-repeat; background-position: 0 100%; background-size: 0 3px; transition: background-size var(--dur) var(--ease), color var(--dur-fast); }
& .site-nav__link:hover, & .site-nav__link[aria-current="page"] { background-size: 100% 3px; color: var(--color-text); }
& .hero { min-height: calc(100svh - var(--header-h)); display: grid; align-content: center; padding-block: var(--space-7) var(--section-y); }
& .hero::before, & .hero--mesh::after { display: none; }
& .hero .hero__title { font-size: clamp(2.6rem, 0.5rem + 11.5vw, 14rem); overflow-wrap: anywhere; line-height: 0.86; text-transform: uppercase; letter-spacing: -0.055em; max-width: none; font-weight: 900; transform: skewY(var(--skew, 0deg)); transform-origin: 0 100%; }
& .hero__title .word:nth-child(3n + 2) .word__inner, & .hero__title .word:nth-child(3n + 2) { color: var(--color-primary); }
& .hero__lead { font-size: var(--text-xl); color: var(--color-text); max-width: 34rem; }
& .hero .split { grid-template-columns: minmax(0, 1fr); }
& .hero__media { width: 100%; aspect-ratio: 16 / 5; max-height: 14rem; border-radius: 999px; border: 2px solid var(--color-text); box-shadow: none; }
& .hero__eyebrow, & .eyebrow { padding: 0.3rem 0.8rem; border: 2px solid var(--color-text); border-radius: 999px; color: var(--color-text); letter-spacing: 0.04em; }
& .section__head { max-width: none; }
& .section__head h2 { font-size: clamp(2.4rem, 0.6rem + 7vw, 6.5rem); text-transform: uppercase; line-height: 0.9; letter-spacing: -0.045em; max-width: 14ch; }
& .btn { border-radius: 999px; text-transform: uppercase; font-weight: 800; letter-spacing: 0.02em; }
& .btn--primary { box-shadow: none; }
& .card, & .bento__item, & .plan { border: 2px solid var(--color-text); border-radius: var(--radius-md); box-shadow: none; background: var(--color-bg); }
& .card--hover:hover, & .bento__item:hover { background: var(--color-primary); color: var(--color-on-primary); transform: translateY(-4px); border-color: var(--color-text); }
& .card--hover:hover .card__text, & .bento__item:hover .card__text, & .card--hover:hover .card__title, & .bento__item:hover .card__title { color: inherit; }
& .card--hover:hover .card__icon, & .bento__item:hover .card__icon { background: var(--color-on-primary); color: var(--color-primary); }
& .marquee { border-block: 2px solid var(--color-text); padding-block: var(--space-3); -webkit-mask-image: none; mask-image: none; transform: skewY(var(--skew, 0deg)); }
& .marquee__item { font-size: clamp(2.5rem, 1rem + 8vw, 7rem); text-transform: uppercase; font-weight: 900; line-height: 1; }
& .marquee__track { animation-duration: 24s; }
& .stat { border-left: 0; border-top: 2px solid var(--color-text); padding-inline: 0; }
& .stat__value { font-size: clamp(3rem, 1rem + 9vw, 8rem); font-weight: 900; letter-spacing: -0.05em; }
& .cta-band { border-radius: 0; background: var(--color-primary); }
& .cta-band__title { font-size: clamp(2.4rem, 1rem + 7vw, 6rem); text-transform: uppercase; line-height: 0.92; max-width: 14ch; }
& .site-footer { border-top: 2px solid var(--color-text); background: none; }
@media (prefers-reduced-motion: reduce) { & .hero__title, & .marquee { transform: none; } }`),

  /* ------------------------------------------------------------------------------------------------ retro: horizon floor */
  retro: sc("retro", `/* retro: synthwave horizon, perspective grid floor, scanlines, chamfered panels, mono labels */
& { --ease: cubic-bezier(0.2, 0.9, 0.2, 1); --dur-slow: 800ms; }
& body::after { content: ""; position: fixed; inset: 0; z-index: 90; pointer-events: none; background: repeating-linear-gradient(0deg, color-mix(in srgb, var(--color-text) 5%, transparent) 0, color-mix(in srgb, var(--color-text) 5%, transparent) 1px, transparent 1px, transparent 3px); }
& .site-header { border-bottom: 1px solid var(--color-primary); background: color-mix(in srgb, var(--color-bg) 92%, transparent); }
& .brand { font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.12em; font-size: var(--text-base); }
& .brand__mark { border-radius: 0; clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%); }
& .site-nav__link, & .site-nav__link:hover, & .site-nav__link[aria-current="page"] { font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; font-size: var(--text-xs); border-radius: 0; background: none; }
& .site-nav__link:hover, & .site-nav__link[aria-current="page"] { color: var(--color-primary); text-shadow: 0 0 12px var(--glow); }
& .site-nav__link[aria-current="page"]::before { content: ">"; margin-right: 0.4em; }
& .hero { text-align: center; min-height: calc(100svh - var(--header-h)); display: grid; align-content: start; padding-block: calc(var(--section-y) * 0.9) calc(var(--section-y) * 3.2); }
& .hero::before { inset: auto auto 2% 50%; width: min(15rem, 44vw); aspect-ratio: 1; border-radius: 50%; transform: translateX(-50%); animation: none; background: repeating-linear-gradient(0deg, transparent 0, transparent 0.55rem, var(--color-bg) 0.55rem, var(--color-bg) 0.8rem), linear-gradient(180deg, var(--color-accent), var(--color-primary)); opacity: 0.55; }
& .hero--mesh::after { display: none; }
& .hero__grid { inset: auto -20% 0 -20%; height: 46%; opacity: 1; background-image: linear-gradient(color-mix(in srgb, var(--color-primary) 70%, transparent) 1px, transparent 1px), linear-gradient(90deg, color-mix(in srgb, var(--color-primary) 70%, transparent) 1px, transparent 1px); background-size: 4rem 4rem; transform: perspective(380px) rotateX(58deg); transform-origin: 50% 100%; -webkit-mask-image: linear-gradient(to top, #000 15%, transparent 95%); mask-image: linear-gradient(to top, #000 15%, transparent 95%); animation: x-floor 5s linear infinite; }
& .hero .split { grid-template-columns: minmax(0, 1fr); justify-items: center; }
& .hero__media { display: none; }
& .hero .hero__title { text-transform: uppercase; letter-spacing: 0.02em; max-width: 16ch; margin-inline: auto; font-size: clamp(2.6rem, 1rem + 7vw, 6.4rem); text-shadow: 2px 0 color-mix(in srgb, var(--color-accent) 80%, transparent), -2px 0 color-mix(in srgb, var(--color-primary) 80%, transparent); }
& .hero__lead { margin-inline: auto; }
& .hero__actions { justify-content: center; }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-mono); letter-spacing: 0.28em; }
& .hero__eyebrow::before, & .eyebrow::before { content: "[ "; }
& .hero__eyebrow::after, & .eyebrow::after { content: " ]"; }
& h2 { text-transform: uppercase; letter-spacing: 0.04em; }
& .card, & .section--alt .card, & .bento__item, & .plan, & .quote, & .faq details, & .stat { border: 1px solid var(--color-primary); border-radius: 0; background: color-mix(in srgb, var(--color-primary) 5%, var(--color-surface-2)); box-shadow: none; clip-path: polygon(0 0, calc(100% - 14px) 0, 100% 14px, 100% 100%, 14px 100%, 0 calc(100% - 14px)); }
& .card--hover:hover, & .bento__item:hover { box-shadow: none; transform: translateY(-3px); }
& .btn { border-radius: 0; text-transform: uppercase; letter-spacing: 0.14em; font-family: var(--font-mono); font-size: var(--text-xs); box-shadow: none; clip-path: polygon(0 0, calc(100% - 10px) 0, 100% 10px, 100% 100%, 10px 100%, 0 calc(100% - 10px)); }
& .btn--ghost { border-color: var(--color-primary); color: var(--color-primary); }
& .marquee { border-block: 1px solid var(--color-primary); background: color-mix(in srgb, var(--color-primary) 8%, transparent); }
& .marquee__item { font-family: var(--font-mono); font-size: var(--text-lg); text-transform: uppercase; letter-spacing: 0.2em; color: var(--color-primary); }
& .marquee__item::after { border-radius: 0; transform: rotate(45deg); }
& .cta-band { border-radius: 0; }
& .site-footer { border-top: 1px solid var(--color-primary); }
@keyframes x-floor { to { background-position: 0 4rem; } }
@media (max-width: 52rem) { & .brand { letter-spacing: 0.04em; font-size: var(--text-sm); } }
@media (prefers-reduced-motion: no-preference) {
  & .hero .hero__title { animation: x-flicker 6s steps(1) infinite; }
  @keyframes x-flicker { 0%, 96%, 100% { opacity: 1; } 97% { opacity: 0.82; } 98% { opacity: 1; } 99% { opacity: 0.9; } }
}`),

  /* ------------------------------------------------------------------------------------------------ organic: paper collage */
  organic: sc("organic", `/* organic: paper grain, blob shapes, tilted cards, wavy section edges, italic serif labels */
& { --dur-slow: 1000ms; }
& body::before { content: ""; position: fixed; inset: 0; z-index: 80; pointer-events: none; opacity: 0.12; mix-blend-mode: multiply; background-image: ${GRAIN}; }
& .site-header { background: color-mix(in srgb, var(--color-bg) 90%, transparent); }
& .brand { font-weight: 600; }
& .brand__mark { border-radius: 63% 37% 54% 46% / 55% 48% 52% 45%; }
& .site-nav__link { font-family: var(--font-display); font-weight: 500; font-size: var(--text-base); }
& .hero::before { border-radius: 63% 37% 54% 46% / 55% 48% 52% 45%; background: radial-gradient(closest-side, color-mix(in srgb, var(--color-primary) 12%, transparent), transparent 72%); animation: x-float 16s ease-in-out infinite alternate; }
& .hero .hero__title { font-weight: 600; letter-spacing: -0.02em; line-height: 1.02; max-width: 14ch; }
& .hero__title .text-gradient { background: none; -webkit-text-fill-color: currentColor; color: var(--color-primary); font-style: italic; text-decoration: underline wavy; text-decoration-color: var(--color-accent); text-decoration-thickness: 0.06em; text-underline-offset: 0.14em; }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-display); font-style: italic; text-transform: none; letter-spacing: 0; font-size: var(--text-lg); font-weight: 500; }
& .card, & .section--alt .card, & .bento__item, & .plan, & .quote { border-radius: 30px 52px 34px 48px / 44px 32px 50px 30px; border: 1.5px solid color-mix(in srgb, var(--color-text) 22%, transparent); box-shadow: 4px 5px 0 color-mix(in srgb, var(--color-text) 10%, transparent); background: var(--color-surface-2); }
& .section--alt .card { background: var(--color-surface); }
& .grid > :nth-child(odd), & .features > :nth-child(odd) { rotate: -0.6deg; }
& .grid > :nth-child(even), & .features > :nth-child(even) { rotate: 0.5deg; }
& .media { border-radius: 58% 42% 46% 54% / 46% 54% 46% 54%; border-width: 0; }
& .btn { border-radius: 999px; border: 1.5px solid var(--color-text); box-shadow: 3px 3px 0 color-mix(in srgb, var(--color-text) 80%, transparent); }
& .btn:hover { box-shadow: 5px 5px 0 color-mix(in srgb, var(--color-text) 80%, transparent); }
& .badge, & .pill { border: 1.5px dashed currentColor; background: transparent; rotate: -2deg; }
& .section--alt::before, & .section--alt::after { content: ""; position: absolute; left: 0; right: 0; height: 14px; background: var(--color-surface); -webkit-mask: ${WAVE} repeat-x center / 80px 14px; mask: ${WAVE} repeat-x center / 80px 14px; }
& .section--alt::before { top: -13px; }
& .section--alt::after { bottom: -13px; transform: scaleY(-1); }
& .cta-band { border-radius: 44px 64px 40px 58px / 54px 40px 62px 38px; }
& .site-footer { background: color-mix(in srgb, var(--color-surface) 70%, transparent); }
@keyframes x-float { to { transform: translate(-4%, 5%) rotate(10deg) scale(1.08); } }`),

  /* ------------------------------------------------------------------------------------------------ stage: 3D product stage */
  stage: sc("stage", `/* stage: spotlit product stage, pointer-driven 3D tilt, glossy glass surfaces, floor glow */
& { --ease: cubic-bezier(0.22, 1, 0.36, 1); --dur-slow: 900ms; }
& .site-header { background: color-mix(in srgb, var(--color-bg) 70%, transparent); }
& .brand { letter-spacing: -0.02em; }
& .hero { text-align: center; perspective: 1400px; padding-block: calc(var(--section-y) * 0.8) calc(var(--section-y) * 1.1); }
& .hero::before { inset: -30% 0 auto 0; margin-inline: auto; width: min(70rem, 120vw); aspect-ratio: 16 / 9; background: radial-gradient(ellipse at 50% 0%, color-mix(in srgb, var(--color-text) 20%, transparent), transparent 62%); transform: translateX(var(--stage-px, 0px)); animation: none; filter: blur(6px); }
& .hero .split { grid-template-columns: minmax(0, 1fr); }
& .hero .hero__title { margin-inline: auto; max-width: 16ch; letter-spacing: -0.04em; }
& .hero__lead { margin-inline: auto; }
& .hero__actions { justify-content: center; }
& .hero .split { text-align: center; justify-items: center; }
& .hero__eyebrow, & .eyebrow { letter-spacing: 0.22em; }
& .hero__media { width: min(100%, 54rem); max-width: 54rem; margin-inline: auto; transform-style: preserve-3d; transform: rotateX(calc(7deg + var(--stage-rx, 0deg))) rotateY(var(--stage-ry, 0deg)); transition: transform 380ms var(--ease); border-radius: 22px; border: 1px solid color-mix(in srgb, var(--color-text) 16%, transparent); box-shadow: 0 1px 0 rgb(255 255 255 / 0.1) inset, 0 60px 90px -40px rgb(0 0 0 / 0.65), 0 0 120px -30px var(--glow); }
& .hero .media.reveal { transform: rotateX(calc(7deg + var(--stage-rx, 0deg))) rotateY(var(--stage-ry, 0deg)); }
& .card, & .section--alt .card, & .bento__item { border-radius: 22px; background: linear-gradient(160deg, color-mix(in srgb, var(--color-text) 9%, var(--color-surface-2)), var(--color-surface-2)); border: 1px solid color-mix(in srgb, var(--color-text) 14%, transparent); box-shadow: 0 1px 0 rgb(255 255 255 / 0.08) inset, 0 30px 50px -30px rgb(0 0 0 / 0.6); }
& .card--hover:hover { transform: translateY(-8px); }
& .card__icon { border-radius: 14px; background: color-mix(in srgb, var(--color-text) 8%, transparent); }
& .btn { border-radius: 14px; }
& .btn--primary { box-shadow: 0 10px 30px -10px var(--glow), 0 1px 0 rgb(255 255 255 / 0.25) inset; }
& .marquee__item { font-size: var(--text-xl); opacity: 0.8; }
& .cta-band { border-radius: 28px; box-shadow: 0 40px 70px -40px rgb(0 0 0 / 0.6); }
& .site-footer { background: none; }`),

  /* ------------------------------------------------------------------------------------------------ story: chaptered scroll */
  story: sc("story", `/* story: chapters, a scroll progress rail, sticky section heads, drop caps, scroll-scrubbed reveals */
& { --section-y: clamp(5rem, 14vw, 11rem); --dur-slow: 900ms; }
& main { counter-reset: chapter; }
& body::after { content: ""; position: fixed; left: var(--space-4); top: 50%; width: 2px; height: 30vh; transform: translateY(-50%); z-index: 40; pointer-events: none; background: linear-gradient(var(--color-primary) calc(var(--sp, 0) * 100%), var(--color-border) calc(var(--sp, 0) * 100%)); }
& .section { min-height: min(100svh, 56rem); display: grid; align-content: center; counter-increment: chapter; }
& .section::before { content: "Chapter " counter(chapter, decimal-leading-zero); position: absolute; top: var(--space-5); left: max(var(--space-5), calc((100% - var(--container)) / 2)); font-family: var(--font-mono); font-size: var(--text-xs); letter-spacing: 0.22em; text-transform: uppercase; color: var(--color-muted); }
& .section--tight { min-height: 0; }
& .section--tight::before { display: none; }
& .hero { min-height: calc(100svh - var(--header-h)); display: grid; align-content: center; }
& .hero .hero__title { font-size: clamp(2.8rem, 1rem + 6vw, 7rem); font-weight: 500; line-height: 0.98; letter-spacing: -0.03em; max-width: 14ch; }
& .hero__lead, & .lead { font-size: var(--text-xl); }
& .eyebrow, & .hero__eyebrow { letter-spacing: 0.3em; }
& .section__head { position: sticky; top: calc(var(--header-h) + var(--space-5)); }
& .section__head h2 { font-size: clamp(2rem, 1rem + 4vw, 4.2rem); font-weight: 500; }
& .prose > p:first-of-type::first-letter { float: left; font-family: var(--font-display); font-size: 4.2em; line-height: 0.8; padding: 0.08em 0.12em 0 0; color: var(--color-primary); }
& .card, & .section--alt .card { background: none; border: 0; border-left: 2px solid var(--color-primary); border-radius: 0; box-shadow: none; padding: var(--space-2) 0 var(--space-2) var(--space-5); }
& .card--hover:hover { transform: none; box-shadow: none; }
& .btn { border-radius: 4px; }
& .cta-band { border-radius: 0; min-height: 50vh; display: grid; align-content: center; }
@media (max-width: 52rem) {
  & .section__head { position: static; }
  & body::after { display: none; }
}
@supports (animation-timeline: view()) {
  @media (prefers-reduced-motion: no-preference) {
    & .reveal { opacity: 1; transform: none; transition: none; animation: x-story-in linear both; animation-timeline: view(); animation-range: entry 0% cover 28%; }
    @keyframes x-story-in { from { opacity: 0; transform: translateY(40px) scale(0.98); filter: blur(6px); } to { opacity: 1; transform: none; filter: none; } }
  }
}`),

  /* ------------------------------------------------------------------------------------------------ bento: tile mosaic */
  bento: sc("bento", `/* bento: a floating pill nav, a tiled hero, mosaic grids of rounded tiles, calm hover lifts */
& { --radius-lg: 28px; --radius-md: 18px; --container: 70rem; }
& .site-header { background: transparent; border-bottom-color: transparent; -webkit-backdrop-filter: none; backdrop-filter: none; box-shadow: none; top: var(--space-3); }
& .site-header.is-scrolled { box-shadow: none; border-bottom-color: transparent; }
& .site-header__bar { margin-top: var(--space-3); padding-inline: var(--space-4); border: 1px solid var(--color-border); border-radius: 999px; background: color-mix(in srgb, var(--color-surface) 86%, transparent); -webkit-backdrop-filter: saturate(160%) blur(14px); backdrop-filter: saturate(160%) blur(14px); box-shadow: var(--shadow-sm); }
& .hero { padding-block: var(--space-7) var(--space-8); }
& .hero > .container { background: var(--color-surface-2); border: 1px solid var(--color-border); border-radius: calc(var(--radius-lg) + 8px); padding: clamp(1.5rem, 4vw, 4rem); position: relative; overflow: hidden; }
& .hero .hero__title { font-size: clamp(2.6rem, 1rem + 5.6vw, 5.4rem); letter-spacing: -0.04em; }
& .hero__eyebrow, & .eyebrow { text-transform: none; letter-spacing: 0; padding: 0.3rem 0.8rem; border-radius: 999px; background: color-mix(in srgb, var(--color-primary) 14%, transparent); color: var(--color-text); font-size: var(--text-sm); font-weight: 700; }
& .features, & .grid { gap: var(--space-3); }
& .card, & .section--alt .card { border-radius: var(--radius-lg); background: var(--color-surface-2); border: 1px solid var(--color-border); box-shadow: none; padding: var(--space-6); }
& .section--alt .card { background: var(--color-surface); }
& .grid > .card:nth-child(4n + 2), & .features > .card:nth-child(4n + 2) { background: color-mix(in srgb, var(--color-primary) 10%, var(--color-surface-2)); }
& .grid > .card:nth-child(4n + 3), & .features > .card:nth-child(4n + 3) { background: color-mix(in srgb, var(--color-accent) 12%, var(--color-surface-2)); }
& .bento { gap: var(--space-3); }
& .bento__item { border-radius: var(--radius-lg); box-shadow: none; }
& .bento__item:nth-child(5n + 3):not(.bento__item--feature) { background: color-mix(in srgb, var(--color-accent) 12%, var(--color-surface-2)); }
& .card--hover:hover, & .bento__item:hover { transform: translateY(-3px); box-shadow: var(--shadow-md); }
& .stats { gap: var(--space-3); }
& .stat { border: 1px solid var(--color-border); border-radius: var(--radius-lg); background: var(--color-surface-2); padding: var(--space-6); }
& .steps { gap: var(--space-3); }
& .step { background: var(--color-surface-2); border: 1px solid var(--color-border); border-radius: var(--radius-lg); padding: var(--space-8) var(--space-5) var(--space-5); }
& .step::before { top: var(--space-5); left: var(--space-5); }
& .marquee { margin-inline: var(--space-4); border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-surface-2); }
& .marquee__item { font-size: var(--text-lg); }
& .cta-band { border-radius: calc(var(--radius-lg) + 8px); }
& .site-footer { margin: var(--section-y) var(--space-3) var(--space-3); border: 1px solid var(--color-border); border-radius: calc(var(--radius-lg) + 8px); }
@media (max-width: 52rem) { & .marquee { margin-inline: var(--space-2); } }`),

  /* ------------------------------------------------------------------------------------------------ webgl: shader field */
  webgl: sc("webgl", `/* webgl: a live fragment-shader field behind the hero (static frame under reduced motion), glass surfaces, glow */
& { --ease: cubic-bezier(0.22, 1, 0.36, 1); --dur-slow: 900ms; }
& .hero { min-height: min(90svh, 56rem); display: grid; align-content: center; }
& .x-gl { position: absolute; inset: 0; width: 100%; height: 100%; z-index: -2; opacity: 0; transition: opacity 1.2s var(--ease); pointer-events: none; }
& .x-gl.is-on { opacity: 1; }
& .hero::before { display: none; }
& .hero--mesh::after { inset: 0; width: auto; aspect-ratio: auto; border-radius: 0; background: linear-gradient(90deg, color-mix(in srgb, var(--color-bg) 62%, transparent), transparent 70%); z-index: -1; animation: none; filter: none; }
& .hero__grid { opacity: 0.25; }
& .hero .hero__title { font-size: clamp(2.8rem, 1rem + 6vw, 7rem); letter-spacing: -0.045em; max-width: 14ch; }
& .hero__eyebrow, & .eyebrow { font-family: var(--font-mono); letter-spacing: 0.2em; }
& .card, & .section--alt .card, & .bento__item { background: color-mix(in srgb, var(--color-surface-2) 72%, transparent); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border: 1px solid color-mix(in srgb, var(--color-primary) 30%, transparent); box-shadow: 0 0 60px -26px var(--glow); border-radius: 14px; }
& .card--hover:hover, & .bento__item:hover { box-shadow: 0 0 70px -18px var(--glow); }
& .btn { border-radius: 8px; }
& .btn--primary { box-shadow: 0 0 32px -6px var(--glow); }
& .marquee__item { font-family: var(--font-mono); font-size: var(--text-lg); letter-spacing: 0.12em; text-transform: uppercase; }
& .cta-band { border-radius: 16px; }
& .site-footer { background: none; }
@media (max-width: 52rem) { & .x-gl.is-on { opacity: 0.55; } }`),
};

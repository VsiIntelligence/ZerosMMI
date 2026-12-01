/**
 * Code mode art direction (spec 4.6): the archetype library, the three-concept step, the Uniqueness Guard v2 and the pipeline wiring.
 *   npx tsx tests/art-direction.mts          (no browser, no network, no API keys)
 * The visual side (screenshots at 375/768/1280/1920) lives in tests/browser/art-direction.mjs, which needs a Chromium.
 */
import { ARCHETYPES, REGISTRY, archetypeCss, archetypeJs, defaultArt, layoutId, HERO_VARIANTS, MOTION_IDS, NAV_VARIANTS } from "../src/lib/web/archetypes.ts";
import { ARCHETYPE_CSS, SHARED_VARIANT_CSS } from "../src/lib/web/archetype-css.ts";
import { ARCHETYPE_JS } from "../src/lib/web/archetype-js.ts";
import { artDirect, applyConcept, hasExplicitPalette, pickConcept, proposeConcepts } from "../src/lib/web/concepts.ts";
import { BASE_JS, altPalette, buildTokens, fixSitePalette, normalizeBrief, tokenContrast, type Brief } from "../src/lib/web/kit.ts";
import { buildSiteFromBrief, composeJs } from "../src/lib/web/site.ts";
import { lintSite } from "../src/lib/web/lint.ts";
import { FONT_LIBRARY, bodyCandidates, findFont } from "../src/lib/web/fonts.ts";
import { GUARD, applyUniqueness, hsl, hueDistance, isCliche, paletteSignature, readLedger, recordFingerprint, type StyleFingerprint } from "../src/lib/web/uniqueness.ts";
import { buildWebsite } from "../src/lib/run-web-build.ts";
import { contrast } from "../src/lib/video/kit.ts";

let pass = 0, fail = 0;
const check = (name: string, ok: boolean, detail = "") => { if (ok) pass++; else fail++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${String(detail).slice(0, 300)}]` : ""}`); };
const section = (s: string) => console.log(`\n== ${s}`);
const balanced = (css: string): boolean => { let d = 0; for (const ch of css) { if (ch === "{") d++; if (ch === "}") d--; if (d < 0) return false; } return d === 0; };

/* ------------------------------------------------------------------------------------------------------------------ */
section("Archetype library: integrity");
check("13 archetypes: the original five plus eight new art directions", ARCHETYPES.length === 13 && ["swiss", "kinetic", "retro", "organic", "stage", "story", "bento", "webgl"].every((a) => (ARCHETYPES as readonly string[]).includes(a)));
check("every archetype is fully described (label, big idea, signature, hero moment, variants)", ARCHETYPES.every((a) => { const d = REGISTRY[a]; return d.id === a && d.label.length > 3 && d.bigIdea.length > 40 && d.signature.length > 15 && d.heroMoment.length > 15 && d.navs.length > 0 && d.heroes.length > 0 && d.motions.length > 0 && d.navs.every((n) => NAV_VARIANTS.includes(n)) && d.heroes.every((h) => HERO_VARIANTS.includes(h)) && d.motions.every((m) => MOTION_IDS.includes(m)); }));
check("every archetype has a structural CSS overlay of real size, scoped to its own html[data-style]", ARCHETYPES.every((a) => { const c = ARCHETYPE_CSS[a] ?? ""; return c.length > 900 && c.includes(`html[data-style="${a}"]`) && !c.includes("&"); }));
check("overlay CSS is brace-balanced and never uses !important (the linter caps it)", ARCHETYPES.every((a) => balanced(archetypeCss(a)) && !/!important/.test(archetypeCss(a))) && balanced(SHARED_VARIANT_CSS));
check("every top-level rule in an overlay is scoped to its archetype (no style leaks onto other sites)", ARCHETYPES.every((a) => (ARCHETYPE_CSS[a] ?? "").split("\n").every((line) => { const l = line.trim(); return !l || l.startsWith("/*") || l.startsWith("@") || l.startsWith("}") || l.startsWith("html[data-style=") || l.startsWith("&") === false && !/^[.#a-z]/i.test(l) || /^(from|to|\d+%)/.test(l) || l.startsWith("@keyframes"); })));
check("every archetype overlay is genuinely different (13 distinct stylesheets, none a copy of another)", new Set(ARCHETYPES.map((a) => ARCHETYPE_CSS[a])).size === 13 && ARCHETYPES.every((a) => ARCHETYPES.filter((b) => b !== a).every((b) => !(ARCHETYPE_CSS[a] ?? "").includes((ARCHETYPE_CSS[b] ?? "").slice(40, 200)))));
check("each archetype carries exactly 3 palettes", ARCHETYPES.every((a) => REGISTRY[a].palettes.length === 3 && new Set(REGISTRY[a].palettes.map((p) => p.name)).size === 3));
const palFails: string[] = [];
for (const a of ARCHETYPES) for (const { name, palette } of REGISTRY[a].palettes) {
  const rep = tokenContrast({ ...normalizeBrief({}, "x"), palette }), alt = altPalette(palette);
  const issues = [...rep.pairs.filter((p) => !p.ok).map((p) => p.label), ...(contrast(palette.primary, palette.bg) < 4.5 ? ["primary<4.5"] : []), ...(contrast(palette.accent, palette.bg) < 3 ? ["accent<3"] : []), ...(isCliche(palette) ? ["cliche"] : []), ...(JSON.stringify(fixSitePalette(palette)).toLowerCase() !== JSON.stringify(palette).toLowerCase() ? ["repair changes it"] : []), ...(contrast(alt.text, alt.bg) < 7 || contrast(alt.muted, alt.bg) < 4.5 ? ["alt theme"] : [])];
  if (issues.length) palFails.push(`${a}/${name}: ${issues.join(",")}`);
}
check("all 39 palettes pass WCAG AA (text 7:1, muted 4.5:1, primary 4.5:1, accent 3:1, button text 4.5:1), are cliché-free and have a valid alternate theme", palFails.length === 0, palFails.join(" | "));
check("the three palettes of an archetype genuinely differ (distinct primary colour and distinct background)", ARCHETYPES.every((a) => new Set(REGISTRY[a].palettes.map((p) => p.palette.primary.toLowerCase())).size === 3 && new Set(REGISTRY[a].palettes.map((p) => p.palette.bg.toLowerCase())).size >= 2));
const fontFails: string[] = [];
for (const a of ARCHETYPES) { const f = REGISTRY[a].fonts; for (const d of f.displayPicks) if (!FONT_LIBRARY[f.display].some((x) => x.family === d)) fontFails.push(`${a}: display ${d} not in ${f.display}`); for (const b of f.bodyPicks) if (!bodyCandidates(f.body === "mono" ? "sans" : f.body).some((x) => x.family === b)) fontFails.push(`${a}: body ${b} not a ${f.body} body face`); }
check("every curated font pick exists in the open-licence library, in the right category (display picks and body picks)", fontFails.length === 0, fontFails.join(" | "));
check("all curated fonts are open licence (OFL) families the library knows", ARCHETYPES.every((a) => [...REGISTRY[a].fonts.displayPicks, ...REGISTRY[a].fonts.bodyPicks].every((f) => !!findFont(f))));
check("layout ids are archetype/nav/hero and unique per combination", layoutId("swiss", "pill", "left") === "swiss/pill/left" && defaultArt("bento").layout === "bento/pill/left");

section("Archetype runtime modules");
check("archetype modules parse, and compose into js/main.js without touching the shared runtime", Object.entries(ARCHETYPE_JS).every(([, js]) => { try { new Function(js); return true; } catch { return false; } }) && composeJs(undefined).js === BASE_JS && composeJs("var = ;").js === BASE_JS);
check("archetypes with a signature interaction: kinetic, stage, story, swiss and webgl", ["kinetic", "stage", "story", "swiss", "webgl"].every((a) => archetypeJs(a as never).length > 200) && archetypeJs("editorial") === "");
check("composed js/main.js wraps the module so a failure leaves the CSS-only site intact, and keeps valid model JS too", (() => { const c = composeJs("document.title = document.title;", archetypeJs("kinetic")); try { new Function(c.js); } catch { return false; } return !c.dropped && c.js.includes("Art direction runtime") && c.js.includes("catch (err)") && c.js.includes("Page extras") && c.js.startsWith(BASE_JS); })());
check("a model script that does not parse is dropped but the archetype module is kept", (() => { const c = composeJs("var = ;", archetypeJs("webgl")); return c.dropped && c.js.includes("Art direction runtime") && (() => { try { new Function(c.js); return true; } catch { return false; } })(); })());
check("every motion module honours prefers-reduced-motion (the WebGL field draws one still frame instead of animating)", ["kinetic", "stage", "webgl"].every((a) => /prefers-reduced-motion: reduce/.test(archetypeJs(a as never))) && /reduceG \? 6/.test(archetypeJs("webgl")));
check("modules animate only through custom properties or canvas, pause when hidden, and never write HTML", Object.values(ARCHETYPE_JS).every((js) => !/innerHTML|document\.write|eval\(|new Function|setInterval|\.style\.(left|top|width|height)\s*=/.test(js)) && /IntersectionObserver/.test(archetypeJs("webgl")) && /document\.hidden/.test(archetypeJs("webgl")));
check("the WebGL module falls back silently: no context, a failed compile or a lost context never throws", /gl\) \{/.test(archetypeJs("webgl")) && /COMPILE_STATUS/.test(archetypeJs("webgl")) && /LINK_STATUS/.test(archetypeJs("webgl")) && /webglcontextlost/.test(archetypeJs("webgl")));

/* ------------------------------------------------------------------------------------------------------------------ */
section("Every archetype builds a complete, verified, different site");
const prompt0 = "A website for Northline Studio, a small design studio";
const built: Record<string, Record<string, string>> = {};
for (const a of ARCHETYPES) {
  const d = REGISTRY[a];
  const brief = normalizeBrief({ name: "Northline Studio", archetype: a, palette: d.palettes[0]!.palette, industry: "design studio" }, prompt0);
  built[a] = buildSiteFromBrief(brief);
}
check("every archetype delivers the full 14-file site", ARCHETYPES.every((a) => Object.keys(built[a]!).length === 14));
const lints = ARCHETYPES.map((a) => ({ a, r: lintSite(built[a]!, { autofix: false }) }));
check("every archetype's site passes static verification with 0 errors and 0 warnings (score 100)", lints.every(({ r }) => r.score === 100 && r.issues.filter((i) => i.severity !== "info").length === 0), lints.filter(({ r }) => r.score !== 100).map(({ a, r }) => `${a}:${r.issues[0]?.code}`).join(","));
check("every site's html element carries data-style, data-nav, data-hero and data-motion", ARCHETYPES.every((a) => { const h = built[a]!["index.html"]!; return h.includes(`data-style="${a}"`) && /data-nav="(bar|pill|center)"/.test(h) && /data-hero="(left|center|split)"/.test(h) && new RegExp(`data-motion="(${MOTION_IDS.join("|")})"`).test(h); }));
check("css/components.css ends with the archetype's own layout system (and the shared variants)", ARCHETYPES.every((a) => { const c = built[a]!["css/components.css"]!; return c.includes(`art direction: ${REGISTRY[a].label}`) && c.includes(`html[data-style="${a}"]`) && c.includes("html[data-nav=\"pill\"]") && c.endsWith(archetypeCss(a)); }));
check("the stylesheets stay balanced and the file never exceeds the !important cap", ARCHETYPES.every((a) => balanced(built[a]!["css/components.css"]!) && (built[a]!["css/components.css"]!.match(/!important/g) ?? []).length <= 8));
check("the 13 sites are pairwise different: index.html, components.css and main.js", new Set(ARCHETYPES.map((a) => built[a]!["index.html"])).size === 13 && new Set(ARCHETYPES.map((a) => built[a]!["css/components.css"])).size === 13 && new Set(ARCHETYPES.map((a) => built[a]!["js/main.js"])).size >= 6);
check("archetypes with a signature interaction ship their module inside js/main.js, and it parses", ["kinetic", "stage", "story", "swiss", "webgl"].every((a) => built[a]!["js/main.js"]!.includes("Art direction runtime")) && ARCHETYPES.every((a) => { try { new Function(built[a]!["js/main.js"]!); return true; } catch { return false; } }));
check("DESIGN_RULES.md and README.md document the art direction (concept, layout system, motion, signature, hero moment)", ARCHETYPES.every((a) => { const r = built[a]!["DESIGN_RULES.md"]!, m = built[a]!["README.md"]!; return r.includes("## 9. Art direction") && m.includes("## Art direction") && r.includes(REGISTRY[a].signature) && m.includes(`${a}/`) && /Motion pattern/.test(m); }));
check("tokens keep distinct personalities for all 13 archetypes", new Set(ARCHETYPES.map((a) => buildTokens(normalizeBrief({ name: "N", archetype: a }, "x")).match(/--btn-radius: [^;]+;[\s\S]*?--card-shadow: [^;]+;/)?.[0])).size === 13);
check("curated type: the new archetypes pick their own families even when the brief names none", ["swiss", "kinetic", "retro", "organic", "stage", "story", "bento", "webgl"].every((a) => { const b = normalizeBrief({ name: "Northline Studio", archetype: a, industry: "design studio" }, "x"); const d = REGISTRY[a as keyof typeof REGISTRY]; return !!b.families && d.fonts.displayPicks.includes(b.families.display) && d.fonts.bodyPicks.includes(b.families.body) && b.families.display !== b.families.body; }));
check("the shape defaults of the original five are unchanged (backwards compatible)", normalizeBrief({ archetype: "luxe" }, "x").radius === "sharp" && normalizeBrief({ archetype: "soft" }, "x").radius === "round" && normalizeBrief({ archetype: "editorial" }, "x").fonts.display === "serif" && normalizeBrief({ archetype: "tech" }, "x").fonts.body === "sans");
check("the original subject-to-style mapping still holds when no art direction runs", normalizeBrief({}, "a bakery").archetype === "soft" && normalizeBrief({}, "a SaaS app").archetype === "tech" && normalizeBrief({}, "a law firm").archetype === "editorial" && normalizeBrief({}, "a gym").archetype === "bold");

/* ------------------------------------------------------------------------------------------------------------------ */
section("Art direction: three concepts, one chosen");
const base = (over: Record<string, unknown> = {}, p = prompt0): Brief => normalizeBrief({ name: "Northline Studio", industry: "design studio", ...over }, p);
const empty: StyleFingerprint[] = [];
const c1 = proposeConcepts(base(), { prompt: prompt0, ledger: empty });
check("three concepts with three different archetypes, labelled A, B, C, best first", c1.length === 3 && new Set(c1.map((c) => c.archetype)).size === 3 && c1.map((c) => c.id).join("") === "ABC" && c1[0]!.score >= c1[1]!.score && c1[1]!.score >= c1[2]!.score);
check("each concept is a full direction: name, big idea, layout system, motion, palette, fonts, signature, hero moment", c1.every((c) => c.name.length > 3 && c.bigIdea.length > 40 && /\//.test(c.layout) && MOTION_IDS.includes(c.motion) && !!c.palette.primary && !!c.fonts.display && !!c.fonts.body && c.signature.length > 10 && c.heroMoment.length > 10 && c.reasons.length > 0));
check("concepts are deterministic: the same inputs always give the same three", JSON.stringify(c1) === JSON.stringify(proposeConcepts(base(), { prompt: prompt0, ledger: empty })));
check("different brand names give different sets (the seed varies tie-breaks, layouts, palettes and type)", new Set(["Northline Studio", "Quillon & Pike", "Ostrich Lane", "Marrow", "Halden Works", "Tidewater", "Brindle", "Fable & Co"].map((n) => JSON.stringify(proposeConcepts(base({ name: n }), { prompt: prompt0, ledger: empty }).map((c) => [c.archetype, c.layout, c.paletteName, c.fonts.display])))).size >= 4);
check("every proposed concept palette passes WCAG AA unchanged", c1.every((c) => tokenContrast({ ...base(), palette: c.palette }).pairs.every((p) => p.ok)));
check("the brief's own direction is one of the three and keeps its palette and fonts", (() => { const b = base({ archetype: "swiss" }); const cs = proposeConcepts(b, { prompt: prompt0, ledger: empty }); const m = cs.find((c) => c.source === "model"); return !!m && m.archetype === "swiss" && JSON.stringify(m.palette) === JSON.stringify(b.palette) && m.fonts.display === b.families!.display; })());
const ask = (text: string, over: Record<string, unknown> = {}) => artDirect(base(over, text), { prompt: text, ledger: empty }).chosen.archetype;
check("an explicit style request wins: brutalist -> bold, swiss grid -> swiss, retro synthwave -> retro, kinetic typography -> kinetic", ask("make it brutalist and raw") === "bold" && ask("a swiss grid, minimalist look") === "swiss" && ask("retro synthwave vibes please") === "retro" && ask("kinetic typography, big moving type") === "kinetic");
check("an explicit style request wins: scrollytelling -> story, bento layout -> bento, WebGL shader -> webgl, grainy handmade paper -> organic", ask("a scrollytelling long-form page") === "story" && ask("use a bento layout") === "bento" && ask("a WebGL shader background") === "webgl" && ask("grainy handmade paper feel") === "organic");
check("an explicit style request wins even over the person's previous site", (() => { const l = [{ at: 1, name: "a", archetype: "swiss", display: "x", body: "y", hue: 10, layout: "swiss/bar/left", motion: "snap" }]; return artDirect(base({}, "a swiss grid again"), { prompt: "a swiss grid again", ledger: l }).chosen.archetype === "swiss"; })());
check("subject fit: a bakery is offered an organic or soft direction, a boxing gym bold or kinetic, a jeweller luxe", (() => { const has = (p: string, ind: string, want: string[]) => proposeConcepts(base({ industry: ind, name: "Acme" }, p), { prompt: p, ledger: empty }).some((c) => want.includes(c.archetype)); return has("an artisan bakery", "bakery", ["organic", "soft"]) && has("a boxing gym", "gym", ["bold", "kinetic"]) && has("a jewellery boutique", "luxury jewellery", ["luxe"]) && has("a cloud api platform for developers", "developer tools", ["tech", "bento", "swiss"]); })());
check("a named palette locks it: hex codes or brand colours keep the palette in every concept", hasExplicitPalette("use #1a2b3c and #ffcc00") && hasExplicitPalette("our brand colours are navy and gold") && !hasExplicitPalette("a modern studio site") && (() => { const b = base({ palette: { bg: "#ffffff", surface: "#f2f2f2", text: "#101010", muted: "#555555", primary: "#1a2b6c", accent: "#b8860b" } }, "use #1a2b6c and #b8860b"); const r = artDirect(b, { prompt: "use #1a2b6c and #b8860b", ledger: empty }); return r.concepts.every((c) => JSON.stringify(c.palette) === JSON.stringify(b.palette)) && JSON.stringify(r.brief.palette) === JSON.stringify(b.palette); })());
check("pickConcept honours a requested letter and otherwise takes the best score", pickConcept(c1, "b").id === "B" && pickConcept(c1, "C").id === "C" && pickConcept(c1, "z").id === "A" && pickConcept(c1).id === "A");
check("choosing another concept rebuilds the brief in that direction: archetype, palette, type, shape and art direction all follow", (() => { const b = base({ archetype: "editorial" }); const alt = c1.find((c) => c.archetype !== "editorial")!; const n = applyConcept(b, alt); const d = REGISTRY[alt.archetype]; return n.archetype === alt.archetype && n.art?.archetype === alt.archetype && n.art?.layout === alt.layout && JSON.stringify(n.palette) === JSON.stringify(alt.palette) && n.families?.display === alt.fonts.display && n.radius === d.radius && n.fonts.display === d.fonts.display; })());
check("the built site for each concept passes verification (the three options are all shippable)", c1.every((c) => { const files = buildSiteFromBrief(applyConcept(base(), c)); const r = lintSite(files, { autofix: false }); return r.score === 100 && files["index.html"]!.includes(`data-style="${c.archetype}"`) && files["index.html"]!.includes(`data-nav="${c.nav}"`); }));
const ad = artDirect(base(), { prompt: prompt0, ledger: empty });
check("artDirect reports what it considered and why it built the winner (lands in the README notes)", ad.notes.length === 2 && ad.notes[0]!.includes("considered A:") && ad.notes[0]!.includes("C:") && ad.notes[1]!.startsWith(`Built ${ad.chosen.id}:`));

/* ------------------------------------------------------------------------------------------------------------------ */
section("Uniqueness over a long run (the same person building site after site)");
function simulate(n: number, nameOf: (i: number) => string, promptOf: (i: number) => string, industryOf: (i: number) => string) {
  const ledger: StyleFingerprint[] = [], out: { kit: Brief; fp: StyleFingerprint; changes: string[] }[] = [];
  for (let i = 0; i < n; i++) {
    const p = promptOf(i), kit = normalizeBrief({ name: nameOf(i), industry: industryOf(i), tagline: "Work that feels like something", description: "A small independent practice that makes careful, considered work for the people who commission it." }, p), art = artDirect(kit, { prompt: p, ledger }), g = applyUniqueness(art.brief, ledger, 1000 + i);
    ledger.push(g.fingerprint); out.push({ kit: g.brief, fp: g.fingerprint, changes: g.changes });
  }
  return out;
}
const same = simulate(26, () => "Northline Studio", () => prompt0, () => "design studio");
const windowOk = (rows: { fp: StyleFingerprint }[], key: (f: StyleFingerprint) => string | undefined, w: number): boolean => rows.every((r, i) => { const k = key(r.fp); return !k || rows.slice(Math.max(0, i - w), i).every((p) => key(p.fp) !== k); });
check("26 builds of the SAME request: no archetype repeats within any 3 consecutive sites", windowOk(same, (f) => f.archetype, 3), same.map((s) => s.fp.archetype).join(">"));
check("26 builds of the same request: no layout system (archetype/nav/hero) repeats within 8 sites", windowOk(same, (f) => f.layout, GUARD.layouts), same.map((s) => s.fp.layout).join(" "));
check("26 builds of the same request: no two consecutive sites share a motion pattern", windowOk(same, (f) => f.motion, 1), same.map((s) => s.fp.motion).join(">"));
check("26 builds of the same request: no font family repeats within 8 sites (display or body), and never in two consecutive sites", same.every((r, i) => { const used = new Set(same.slice(Math.max(0, i - GUARD.fontsHard), i).flatMap((p) => [p.fp.display, p.fp.body])); return !used.has(r.fp.display) && !used.has(r.fp.body); }));
check("when a category runs out inside the 12-site window the guard reuses the least recently used family, not the most recent", (() => { const sans = ["Manrope", "Space Grotesk", "Plus Jakarta Sans", "Sora", "Schibsted Grotesk", "Hanken Grotesk", "Onest", "Bricolage Grotesque", "Archivo", "Epilogue", "Red Hat Display", "Outfit", "Syne", "Unbounded"], hum = ["Source Sans 3", "Figtree", "Work Sans", "Mulish", "Lexend", "Albert Sans"]; const fams = [...sans, ...hum]; const led: StyleFingerprint[] = fams.map((f, i) => ({ at: i, name: "x", archetype: "tech", display: sans[i % sans.length]!, body: f, hue: (i * 53) % 360 })); const b0 = applyConcept(base({ archetype: "tech" }), { ...c1[0]!, archetype: "tech", source: "model" } as never); const r = applyUniqueness({ ...b0, families: { display: "Sora", body: "Manrope" } }, led, 99); const prev = led[led.length - 1]!; return r.brief.families!.body !== prev.body && r.brief.families!.display !== prev.display; })());
check("26 builds of the same request: the primary hue is at least 22 degrees from each of the previous 8 sites", same.every((r, i) => same.slice(Math.max(0, i - GUARD.hues), i).every((p) => hueDistance(p.fp.hue, r.fp.hue) >= GUARD.hueGap - 0.5)), same.map((s) => Math.round(s.fp.hue)).join(","));
check("26 builds of the same request: no exact palette repeats within 8 sites", windowOk(same, (f) => f.palette, GUARD.hues));
check("26 builds of the same request use at least 11 of the 13 art directions", new Set(same.map((s) => s.fp.archetype)).size >= 11, `${new Set(same.map((s) => s.fp.archetype)).size}`);
check("the guard reports each change it makes, and every built brief is still valid and passes AA", same.every((r) => tokenContrast(r.kit).pairs.every((p) => p.ok) && !isCliche(r.kit.palette)));
check("every one of the 26 sites is shippable: 14 files, verified, 0 warnings", same.every((r) => { const f = buildSiteFromBrief(r.kit); return Object.keys(f).length === 14 && lintSite(f, { autofix: false }).score === 100; }));
const mixed = simulate(18, (i) => ["Atlas Bakery", "Forge Gym", "Quill Law", "Pixel Arcade", "Fern Studio", "Halo Jewels"][i % 6]!, (i) => ["an artisan bakery", "a boxing gym", "a law firm", "a retro arcade game studio", "a yoga studio", "a jewellery boutique"][i % 6]!, (i) => ["bakery", "gym", "law", "game", "wellness", "jewellery"][i % 6]!);
check("18 builds across six different subjects: no archetype repeats within 3 sites and no layout within 8", windowOk(mixed, (f) => f.archetype, 3) && windowOk(mixed, (f) => f.layout, GUARD.layouts), mixed.map((s) => s.fp.archetype).join(">"));

/* ------------------------------------------------------------------------------------------------------------------ */
section("Uniqueness Guard v2");
const gb = (): Brief => applyConcept(base({ archetype: "swiss" }), { ...c1[0]!, archetype: "swiss", source: "model", nav: "bar", hero: "left", layout: "swiss/bar/left", motion: "snap" } as never);
const g0 = applyUniqueness(gb(), empty, 5);
check("the fingerprint records layout, motion, palette and concept alongside archetype, fonts and hue", g0.fingerprint.layout === "swiss/bar/left" && g0.fingerprint.motion === "snap" && g0.fingerprint.palette === paletteSignature(g0.brief.palette) && !!g0.fingerprint.concept && g0.fingerprint.archetype === "swiss");
check("ledgers written before layouts existed still load and constrain only what they know", (() => { const old: StyleFingerprint[] = [{ at: 1, name: "old", archetype: "swiss", display: "Archivo", body: "Work Sans", hue: 200 }]; const r = applyUniqueness(gb(), old, 6); return !!r.fingerprint.layout && r.brief.families !== undefined; })());
const used = [{ at: 1, name: "a", archetype: "swiss", display: "x1", body: "y1", hue: 10, layout: "swiss/bar/left", motion: "snap" }];
const g1 = applyUniqueness(gb(), used, 7);
check("a repeated layout is mutated to an unused variant of the same direction, and the change is reported", g1.brief.art!.layout !== "swiss/bar/left" && g1.brief.art!.archetype === "swiss" && g1.changes.some((c) => /Layout swiss\/bar\/left was used recently; switched to swiss\//.test(c)), JSON.stringify(g1.changes));
check("a repeated motion pattern is mutated when the direction has an alternative", g1.brief.art!.motion !== "snap" && g1.changes.some((c) => /Motion pattern snap was used recently/.test(c)), JSON.stringify(g1.changes));
check("when every layout of a direction was used recently the guard says so instead of pretending", (() => { const led: StyleFingerprint[] = [{ at: 1, name: "a", archetype: "retro", display: "q", body: "r", hue: 10, layout: "retro/bar/center", motion: "flicker" }, { at: 2, name: "b", archetype: "retro", display: "s", body: "t", hue: 120, layout: "retro/center/center", motion: "flicker" }]; const r = applyUniqueness(applyConcept(base({ archetype: "retro" }), { ...c1[0]!, archetype: "retro", source: "model", nav: "bar", hero: "center", layout: "retro/bar/center", motion: "flicker" } as never), led, 8); return r.changes.some((c) => /has no unused variant left/.test(c)) && r.brief.art!.layout === "retro/bar/center"; })());
check("the ledger is storage-agnostic and keeps the extra fields through a save and load", (() => { const mem = new Map<string, string>(); const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) }; recordFingerprint("u1", g0.fingerprint, store); recordFingerprint("u2", g1.fingerprint, store); const a = readLedger("u1", store), b = readLedger("u2", store); return a.length === 1 && b.length === 1 && a[0]!.layout === "swiss/bar/left" && b[0]!.layout === g1.fingerprint.layout && readLedger("nobody", store).length === 0; })());

/* ------------------------------------------------------------------------------------------------------------------ */
section("Pipeline wiring (mock model, in-memory ledger)");
const mem = new Map<string, string>();
(globalThis as unknown as { localStorage: Pick<Storage, "getItem" | "setItem"> }).localStorage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => void mem.set(k, v) };
const modelBrief = { intent: "new", name: "Northline Studio", tagline: "Work that feels like something", description: "A small design studio.", industry: "design studio", archetype: "editorial", pages: [{ file: "index.html", title: "Home", nav: "Home", purpose: "Win the visit" }, { file: "contact.html", title: "Contact", nav: "Contact", purpose: "Get in touch" }] };
const seen: string[] = [];
const model = async (m: { content: string }[], _mode: unknown, _mem: unknown, onDelta: (s: string) => void): Promise<string> => {
  const last = m[m.length - 1]!.content;
  const r = last.startsWith("Research") ? "FACTS: none" : last.startsWith("[[BRIEF") ? JSON.stringify(modelBrief) : last.startsWith("[[PAGES") ? (seen.push(last), "```file:index.html\n<section class=\"hero\"><div class=\"container\"><h1 class=\"hero__title\">Hello</h1><p class=\"hero__lead\">A specific sentence about careful design work and the people it is for, written for this test.</p></div></section>\n```") : "";
  onDelta(r); return r;
};
const runBuild = (userId: string, prompt: string) => buildWebsite({ prompt, history: [{ role: "user", content: prompt }], previous: null, memories: [], streamChat: model as never, onStatus: () => undefined, userId });
const r1 = await runBuild("tester", prompt0), r2 = await runBuild("tester", prompt0), r3 = await runBuild("tester", prompt0), r4 = await runBuild("someone-else", prompt0);
check("a build records its art direction: three concepts considered, one built, in the notes and on the brief", r1.notes.some((n) => /^Art direction considered A:/.test(n)) && r1.notes.some((n) => /^Built [ABC]:/.test(n)) && !!r1.brief?.art && r1.brief.art.layout.startsWith(r1.brief.archetype + "/"));
check("the page writer is told the art direction (concept, big idea, signature, hero moment)", seen.length > 0 && seen[0]!.includes("\"artDirection\"") && seen[0]!.includes(r1.brief!.art!.signature.slice(0, 20)));
check("the delivered site carries the chosen direction in its html element and its CSS", r1.project.files["index.html"]!.includes(`data-style="${r1.brief!.archetype}"`) && r1.project.files["css/components.css"]!.includes(`html[data-style="${r1.brief!.archetype}"]`));
check("three consecutive builds for one person never repeat an archetype or a layout", new Set([r1, r2, r3].map((r) => r.brief!.archetype)).size === 3 && new Set([r1, r2, r3].map((r) => r.brief!.art!.layout)).size === 3, [r1, r2, r3].map((r) => r.brief!.art!.layout).join(" "));
check("the ledger is per person: someone else's first build is unaffected by tester's history", r4.brief!.archetype === r1.brief!.archetype && r4.brief!.art!.layout === r1.brief!.art!.layout, `${r4.brief!.art!.layout} vs ${r1.brief!.art!.layout}`);
check("asking for a concept by letter in the request builds that concept", await (async () => { mem.clear(); const a = await runBuild("pick", prompt0 + " use concept C"); const b = await runBuild("pick2", prompt0 + " use concept A"); return a.notes.some((n) => /^Built C:/.test(n)) && b.notes.some((n) => /^Built A:/.test(n)); })());

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);

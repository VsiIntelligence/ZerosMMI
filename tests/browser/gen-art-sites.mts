// Writes one generated site per art direction (default variants) and one more per direction with the LAST nav / hero / motion variant,
// so the browser check covers every direction and the alternate layouts. Usage: tsx tests/browser/gen-art-sites.mts <outDir>
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { ARCHETYPES, REGISTRY, defaultArt, layoutId } from "../../src/lib/web/archetypes.ts";
import { normalizeBrief } from "../../src/lib/web/kit.ts";
import { buildSiteFromBrief } from "../../src/lib/web/site.ts";

const out = process.argv[2] ?? "/tmp/zeros-art-sites";
rmSync(out, { recursive: true, force: true });
const manifest: { dir: string; archetype: string; variant: string; layout: string; motion: string }[] = [];
for (const a of ARCHETYPES) {
  const d = REGISTRY[a];
  for (const variant of ["default", "alt"] as const) {
    const base = defaultArt(a);
    const nav = variant === "alt" ? d.navs[d.navs.length - 1]! : base.nav, hero = variant === "alt" ? d.heroes[d.heroes.length - 1]! : base.hero, motion = variant === "alt" ? d.motions[d.motions.length - 1]! : base.motion;
    const pal = d.palettes[variant === "alt" ? 1 : 0]!;
    const brief = { ...normalizeBrief({ name: "Northline Studio", archetype: a, palette: pal.palette, industry: "design studio", tagline: "Work that feels like something", description: "A small studio making careful things for people who notice, from first sketch to the last detail." }, "A website for Northline Studio"), art: { ...base, nav, hero, motion, layout: layoutId(a, nav, hero), paletteName: pal.name } };
    const dir = `${a}-${variant}`;
    for (const [f, c] of Object.entries(buildSiteFromBrief(brief))) { const p = join(out, dir, f); mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, c); }
    manifest.push({ dir, archetype: a, variant, layout: layoutId(a, nav, hero), motion });
  }
}
writeFileSync(join(out, "manifest.json"), JSON.stringify(manifest, null, 1));
console.log(`wrote ${manifest.length} sites to ${out}`);

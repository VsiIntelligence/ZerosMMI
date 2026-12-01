// Rendered-page checks for the 13 art directions (spec 4.6 step 8, in the browser): no errors, no sideways scroll at 375/768/1280/1920,
// WCAG AA contrast measured from real pixels in both themes, and each signature interaction actually responds.
// Needs Chromium for Playwright. Usage: node tests/browser/run-art-direction.mjs [--quick]   (about three minutes; --quick = 1280 + 375 only)
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, mkdirSync } from "node:fs";
import { chromium } from "playwright";

const quick = process.argv.includes("--quick"), root = "/tmp/zeros-art-sites", shots = process.env.ART_SHOTS ?? "";
const gen = spawnSync("npx", ["tsx", "tests/browser/gen-art-sites.mts", root], { encoding: "utf8" });
if (gen.status !== 0) { console.log(gen.stdout, gen.stderr); process.exit(1); }
const manifest = JSON.parse(readFileSync(`${root}/manifest.json`, "utf8"));
if (shots) mkdirSync(shots, { recursive: true });
let pass = 0, fail = 0;
const check = (name, ok, detail = "") => { if (ok) pass++; else fail++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${String(detail).slice(0, 360)}]` : ""}`); };

const browser = await chromium.launch({ args: ["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"] });

/** In-page: every visible text run in the current viewport, with its colour, size, weight and effective opacity (viewport coordinates). */
const collectText = () => {
  const out = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const n = walker.currentNode, t = (n.nodeValue || "").trim(), el = n.parentElement;
    if (!t || !el || el.closest("script,style,noscript,svg,[aria-hidden='true'],.skip-link,.sr-only,.marquee")) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none") continue;
    const closed = el.closest("details:not([open])"); if (closed && !el.closest("summary")) continue; // the answer of a closed FAQ item is not on screen
    let alpha = 1; for (let e = el; e; e = e.parentElement) alpha *= parseFloat(getComputedStyle(e).opacity);
    if (alpha < 0.05) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    const b = r.getBoundingClientRect();
    if (b.width < 3 || b.height < 3 || b.bottom <= 0 || b.top >= innerHeight || b.right <= 0 || b.left >= innerWidth) continue;
    const hdr = document.querySelector(".site-header"), hb = hdr ? hdr.getBoundingClientRect().bottom : 0;
    if (hdr && !hdr.contains(el) && b.top < hb && getComputedStyle(hdr).position !== "static") continue; // partly scrolled under the sticky header: not fully visible there
    const hit = document.elementFromPoint(Math.min(innerWidth - 1, Math.max(0, b.left + b.width / 2)), Math.min(innerHeight - 1, Math.max(0, b.top + b.height / 2)));
    if (hit && !(el.contains(hit) || hit.contains(el))) continue; // covered by something else (sticky header, an open overlay): not what a reader sees there
    out.push({ x: b.left, y: b.top, w: b.width, h: b.height, color: cs.color, alpha, size: parseFloat(cs.fontSize), weight: parseInt(cs.fontWeight) || 400, text: t.slice(0, 32), tag: el.tagName.toLowerCase() });
  }
  return out;
};
/** In-page: contrast of each text run against the pixels actually painted behind it (a viewport screenshot taken with the text hidden). */
const measure = async ({ png, items, vw, vh }) => {
  const img = new Image(); img.src = "data:image/png;base64," + png; await img.decode();
  const c = document.createElement("canvas"); c.width = img.width; c.height = img.height; const g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const parse = (s) => { const m = /rgba?\(([^)]+)\)/.exec(s); if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2]]; } const q = /color\(srgb ([^)]+)\)/.exec(s); if (q) { const p = q[1].split(/[ /]+/).filter(Boolean).map(Number); return [p[0] * 255, p[1] * 255, p[2] * 255]; } return null; };
  const lum = (r, g2, b) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g2) + 0.0722 * f(b); };
  const bad = [];
  for (const it of items) {
    const x0 = Math.max(0, Math.floor(it.x)), y0 = Math.max(0, Math.floor(it.y)), w = Math.max(1, Math.min(Math.ceil(it.w), vw - x0)), h = Math.max(1, Math.min(Math.ceil(it.h), vh - y0));
    const data = g.getImageData(x0, y0, w, h).data, ps = [], stride = 4 * Math.max(1, Math.floor(data.length / 4 / 300));
    for (let i = 0; i < data.length; i += stride) ps.push([data[i], data[i + 1], data[i + 2]]);
    const col = parse(it.color); if (!col) continue;
    const ys = ps.map((p) => lum(p[0], p[1], p[2])).sort((a, b) => a - b), tl0 = lum(col[0], col[1], col[2]), bgMed = ys[Math.floor(ys.length / 2)];
    // text colour blended with its backdrop by the effective opacity, then compared with the hardest background pixel (lightest under light text, darkest under dark text)
    const tl = it.alpha < 1 ? tl0 * it.alpha + bgMed * (1 - it.alpha) : tl0, bgL = tl > bgMed ? ys[Math.floor(ys.length * 0.95)] : ys[Math.floor(ys.length * 0.05)];
    const ratio = (Math.max(tl, bgL) + 0.05) / (Math.min(tl, bgL) + 0.05), large = it.size >= 24 || (it.size >= 18.66 && it.weight >= 700);
    if (ratio < (large ? 3 : 4.5)) bad.push(`${it.tag} "${it.text}" ${ratio.toFixed(2)}:1 (${Math.round(it.size)}px at ${Math.round(it.x)},${Math.round(it.y)}; text L${tl.toFixed(2)} on L${bgL.toFixed(2)})`);
  }
  return bad;
};

/** Scrolls the page one viewport at a time; at each stop the text is hidden, the viewport is captured and every visible text run measured. */
async function scan(page, dir, tag, vw, vh) {
  const total = await page.evaluate(() => document.documentElement.scrollHeight), seen = new Set(), bad = [];
  for (let y = 0; y < total; y += Math.round(vh * 0.8)) {
    await page.evaluate((yy) => window.scrollTo(0, yy), y); await page.waitForTimeout(150);
    // sample only once every CSS animation and transition has settled: a reveal fading in mid-sample mixes two opacities
    await page.evaluate(async () => {
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const t0 = performance.now();
      while (performance.now() - t0 < 1500 && document.getAnimations().some((a) => a.playState === "running")) await new Promise((r) => setTimeout(r, 40));
    });
    const items = await page.evaluate(collectText);
    const style = await page.addStyleTag({ content: "*,*::before,*::after{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important;caret-color:transparent!important}" });
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))); // let the hidden-text style paint before capturing
    const png = (await page.screenshot()).toString("base64");
    if (shots && y === 0) await page.screenshot({ path: `${shots}/${dir}-${tag}.png` });
    await style.evaluate((e) => e.remove());
    for (const b of await page.evaluate(measure, { png, items, vw, vh })) if (!seen.has(b)) { seen.add(b); bad.push(b); }
  }
  return bad;
}

const sizes = quick ? [[1280, 800], [375, 812]] : [[375, 812], [768, 1024], [1280, 800], [1920, 1080]];
/** One site: errors, overflow, headline clipping and pixel-measured contrast. Returns [name, ok, detail] rows so sites can run in parallel and still print in order. */
/** Structural accessibility checks in the page: a subset of the rules axe-core checks (axe-core itself is not installed in this environment). */
const a11yCheck = () => {
  const issues = [];
  if (!document.documentElement.getAttribute("lang")) issues.push("html has no lang");
  if (!document.title || !document.title.trim()) issues.push("no page title");
  const h1 = document.querySelectorAll("h1").length;
  if (h1 !== 1) issues.push(`expected one h1, found ${h1}`);
  let last = 0;
  for (const h of document.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    const lvl = Number(h.tagName[1]);
    if (last && lvl > last + 1) { issues.push(`heading jumps from h${last} to h${lvl}`); break; }
    last = lvl;
  }
  if (Array.from(document.querySelectorAll("img")).some((i) => !i.hasAttribute("alt"))) issues.push("image without alt text");
  const named = (el) => {
    if ((el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.getAttribute("title") || "").trim()) return true;
    if ((el.textContent || "").trim()) return true;
    return Array.from(el.querySelectorAll("img")).some((i) => (i.getAttribute("alt") || "").trim());
  };
  const unnamed = Array.from(document.querySelectorAll("a[href], button")).filter((el) => !el.closest("[aria-hidden='true']") && !named(el));
  if (unnamed.length) issues.push(`${unnamed.length} link(s) or button(s) without an accessible name`);
  const fields = Array.from(document.querySelectorAll("input:not([type=hidden]), select, textarea"));
  const unlabelled = fields.filter((el) => !(el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || el.closest("label")));
  if (unlabelled.length) issues.push(`${unlabelled.length} form field(s) without a label`);
  if (!document.querySelector("main")) issues.push("no main landmark");
  return issues;
};

/** Installed before each page loads: Largest Contentful Paint, layout shift (without recent input) and long tasks, read after the page settles. */
const perfInit = () => {
  const perf = { lcp: 0, lcpEntries: 0, cls: 0, longTasks: 0 };
  window.__zerosPerf = perf;
  const watch = (type, fn) => { try { new PerformanceObserver((l) => l.getEntries().forEach(fn)).observe({ type, buffered: true }); } catch { /* not supported here */ } };
  watch("largest-contentful-paint", (e) => { perf.lcpEntries += 1; perf.lcp = Math.max(perf.lcp, e.startTime); });
  watch("layout-shift", (e) => { if (!e.hadRecentInput) perf.cls += e.value; });
  watch("longtask", () => { perf.longTasks += 1; });
};

/** Installed before each page loads: the browser's event-timing entries (interactions slower than 16 ms). */
const inpInit = () => {
  window.__zerosInp = [];
  try { new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__zerosInp.push(e.duration))).observe({ type: "event", durationThreshold: 16, buffered: true }); } catch { /* not supported here */ }
};

async function runSite(m) {
  const url = `file://${root}/${m.dir}/index.html`, problems = [], overflow = [], clipped = [], rows = [];
  const perfs = [];
  for (const [w, h] of sizes) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion: "reduce" }), page = await ctx.newPage();
    page.on("pageerror", (e) => problems.push(`${w}: ${e.message}`));
    page.on("console", (c) => { if (c.type() === "error" && !/fonts\.(googleapis|gstatic)|ERR_(INTERNET|NAME|FAILED|CONNECTION)|Failed to load resource/.test(c.text())) problems.push(`${w}: ${c.text().slice(0, 120)}`); });
    await page.addInitScript(perfInit);
    await page.goto(url, { waitUntil: "load" }); await page.waitForTimeout(600);
    await page.waitForFunction(() => window.__zerosPerf && window.__zerosPerf.lcpEntries > 0, null, { timeout: 3000 }).catch(() => {});
    perfs.push({ w, ...(await page.evaluate(() => window.__zerosPerf ?? null)) });
    const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    if (o > 1) overflow.push(`${w}px +${o}`);
    const t = await page.evaluate(() => { const e = document.querySelector("h1"); return e ? e.scrollWidth - e.clientWidth : 0; });
    if (t > 2) clipped.push(`${w}px h1 +${t}`);
    await ctx.close();
  }
  const perfProblems = [];
  for (const p of perfs) {
    if (!(p.lcpEntries > 0)) perfProblems.push(`${p.w}px: no largest contentful paint recorded`);
    else if (p.lcp > 2500) perfProblems.push(`${p.w}px: LCP ${Math.round(p.lcp)} ms (budget 2500)`);
    if ((p.cls || 0) > 0.1) perfProblems.push(`${p.w}px: layout shift ${p.cls.toFixed(3)} (budget 0.1)`);
  }
  console.log(`  perf ${m.dir}: ${perfs.map((p) => `${p.w}px LCP ${Math.round(p.lcp || 0)} ms, CLS ${(p.cls || 0).toFixed(3)}, long tasks ${p.longTasks || 0}`).join("; ")}`);
  rows.push([`${m.dir}: Largest Contentful Paint at most 2.5 s and layout shift at most 0.1 at every measured width`, perfProblems.length === 0, perfProblems.join("; ")]);
  rows.push([`${m.dir} (${m.layout}, ${m.motion}): loads without errors`, problems.length === 0, problems.join(" | ")]);
  rows.push([`${m.dir}: no sideways scroll and the headline is never clipped at ${sizes.map((s) => s[0]).join("/")}`, overflow.length === 0 && clipped.length === 0, [...overflow, ...clipped].join(" | ")]);
  // contrast from real pixels: desktop default theme, desktop alternate theme, mobile default theme
  const worst = [];
  for (const [w, h, theme] of [[1280, 800, ""], [1280, 800, "alt"], [375, 812, ""]]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion: "reduce" }), page = await ctx.newPage();
    if (theme) await page.addInitScript(() => document.documentElement.setAttribute("data-theme", "alt"));
    await page.goto(url, { waitUntil: "load" });
    await page.waitForTimeout(200);
    for (const b of await scan(page, m.dir, `${w}${theme}`, w, h)) worst.push(`${w}${theme ? "/alt" : ""}: ${b}`);
    await ctx.close();
  }
  rows.push([`${m.dir}: every text run meets WCAG AA measured on rendered pixels (default and alternate theme, desktop and phone)`, worst.length === 0, worst.slice(0, 4).join(" | ")]);
  {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" }), page = await ctx.newPage();
    await page.goto(url, { waitUntil: "load" }); await page.waitForTimeout(150);
    const issues = await page.evaluate(a11yCheck);
    rows.push([`${m.dir}: structural accessibility checks (lang, title, one h1, heading order, image alt, names on links and buttons, labelled fields, main landmark)`, issues.length === 0, issues.join("; ")]);
    await ctx.close();
  }
  {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" }), page = await ctx.newPage();
    await page.addInitScript(inpInit);
    await page.goto(url, { waitUntil: "load" }); await page.waitForTimeout(400);
    // keyboard: the first four Tab stops must show a visible focus indicator
    const focusResults = [];
    for (let i = 0; i < 4; i++) {
      await page.keyboard.press("Tab");
      focusResults.push(await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body) return null;
        const cs = getComputedStyle(el);
        return (cs.outlineStyle !== "none" && cs.outlineWidth !== "0px") || (cs.boxShadow !== "none" && cs.boxShadow !== "");
      }));
    }
    const hidden = focusResults.filter((v) => v === false).length;
    rows.push([`${m.dir}: a visible keyboard focus indicator on the first four Tab stops`, hidden === 0, hidden ? `${hidden} Tab stop(s) without a visible focus indicator` : ""]);
    await ctx.close();
  }
  return rows;
}
/** Timed interaction, run ONE SITE AT A TIME (never beside other sites: parallel pages made the timings meaningless).
 *  The proxy is click-to-next-frame for a header control: the median of five clicks. It is a proxy for INP, not INP. */
async function interactionRows(m) {
  const rows = [];
  const url = `file://${root}/${m.dir}/index.html`;
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: "reduce" }), page = await ctx.newPage();
  await page.addInitScript(inpInit);
  await page.goto(url, { waitUntil: "load" }); await page.waitForTimeout(400);
  const header = await page.$(".site-header button");
  if (!header) {
    rows.push([`${m.dir}: click-to-next-frame (no header control to measure: not applicable)`, true, ""]);
    await ctx.close();
    return rows;
  }
  await header.click();
  await page.waitForTimeout(300);
  const inp = await page.evaluate(() => Math.max(0, ...window.__zerosInp));
  const samples = [];
  for (let i = 0; i < 5; i++) {
    samples.push(await page.evaluate(async () => {
      const btn = document.querySelector(".site-header button");
      const t0 = performance.now();
      btn.click();
      const handler = performance.now() - t0;
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));
      return { handler: Math.round(handler), frame: Math.round(performance.now() - t0) };
    }));
  }
  const frames = samples.map((s) => s.frame).sort((a, b) => a - b);
  const proxy = { handler: Math.max(...samples.map((s) => s.handler)), median: frames[2], worst: frames[4] };
  rows.push([`${m.dir}: median click-to-next-frame at most 200 ms over five clicks (a proxy for INP, measured here)`, proxy.median <= 200, `median ${proxy.median} ms, worst ${proxy.worst} ms`]);
  console.log(`  interaction ${m.dir}: click-to-frame median ${proxy.median} ms, worst ${proxy.worst} ms (handler max ${proxy.handler} ms); event timing with harness input ${Math.round(inp)} ms, not used as INP`);
  await ctx.close();
  return rows;
}

const only = process.env.ART_ONLY ? process.env.ART_ONLY.split(",") : null, todo = manifest.filter((m) => !only || only.includes(m.dir)), CONC = 4;
for (let i = 0; i < todo.length; i += CONC) for (const rows of await Promise.all(todo.slice(i, i + CONC).map(runSite))) for (const [n, ok, d] of rows) check(n, ok, d);
for (const m of todo) for (const [n, ok, d] of await interactionRows(m)) check(n, ok, d);

/* signature interactions, with motion allowed */
const open = async (dir, w = 1280, h = 800, reduced = "no-preference") => { const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion: reduced }), page = await ctx.newPage(); await page.goto(`file://${root}/${dir}/index.html`, { waitUntil: "load" }); await page.waitForTimeout(500); return { ctx, page }; };
{
  const { ctx, page } = await open("webgl-default");
  const hero = await page.$(".hero"), box = await hero.boundingBox(), clip = { x: box.x, y: Math.max(0, box.y), width: Math.min(box.width, 1280), height: Math.min(box.height, 700) };
  const on = await page.evaluate(() => { const c = document.querySelector("canvas.x-gl"); return !!c && c.classList.contains("is-on") && c.width > 100; });
  const a = createHash("sha1").update(await page.screenshot({ clip })).digest("hex"); await page.mouse.move(900, 300); await page.waitForTimeout(900);
  const b = createHash("sha1").update(await page.screenshot({ clip })).digest("hex");
  check("webgl: the shader field mounts behind the hero and animates (frames differ over time)", on && a !== b, `${on} ${a === b}`);
  await ctx.close();
  const r = await open("webgl-default", 1280, 800, "reduce"), c1 = createHash("sha1").update(await r.page.screenshot({ clip })).digest("hex"); await r.page.waitForTimeout(900);
  const c2 = createHash("sha1").update(await r.page.screenshot({ clip })).digest("hex");
  check("webgl: under reduced motion the field is one still frame (nothing moves)", c1 === c2 && (await r.page.evaluate(() => !!document.querySelector("canvas.x-gl.is-on"))));
  await r.ctx.close();
}
{
  const { ctx, page } = await open("stage-default"); const hero = await page.$(".hero"), b = await hero.boundingBox();
  await page.mouse.move(b.x + b.width * 0.9, b.y + b.height * 0.2, { steps: 6 }); await page.waitForTimeout(500);
  const ry = await page.evaluate(() => parseFloat(getComputedStyle(document.querySelector(".hero")).getPropertyValue("--stage-ry")));
  check("stage: the hero panel tilts toward the pointer (custom property follows the cursor)", Math.abs(ry) > 2, `ry=${ry}`);
  await ctx.close();
}
{
  const { ctx, page } = await open("kinetic-default");
  await page.mouse.wheel(0, 900); await page.waitForTimeout(60);
  const skew = await page.evaluate(() => Math.abs(parseFloat(document.querySelector(".marquee")?.style.getPropertyValue("--skew") || "0")));
  check("kinetic: scroll velocity skews the marquee", skew > 0.2, `skew=${skew}`);
  await ctx.close();
}
{
  const { ctx, page } = await open("swiss-default"); await page.keyboard.press("g");
  const on = await page.evaluate(() => document.documentElement.classList.contains("show-grid")); await page.keyboard.press("g");
  const off = await page.evaluate(() => !document.documentElement.classList.contains("show-grid"));
  check("swiss: pressing G shows and hides the 12-column grid", on && off);
  await ctx.close();
}
{
  const { ctx, page } = await open("story-default"); await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight)); await page.waitForTimeout(250);
  const sp = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--sp")));
  check("story: the progress rail fills as the page scrolls", sp > 0.9, `sp=${sp}`);
  await ctx.close();
}
{
  const { ctx, page } = await open("retro-default");
  const names = await page.evaluate(() => getComputedStyle(document.querySelector(".hero__grid")).animationName);
  check("retro: the grid floor scrolls when motion is allowed", /x-floor/.test(names), names);
  await ctx.close();
}
await browser.close();
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);

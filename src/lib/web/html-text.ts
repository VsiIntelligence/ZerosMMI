/**
 * HTML to readable text, in ONE linear pass. (A regex with a lazy `[\s\S]*?` per tag is quadratic on a page full of unclosed tags,
 * which a hostile site can serve to stall the server.) Scripts, styles, navigation, forms, footers and embeds are dropped; block tags
 * become line breaks; the page title comes first.
 */
const SKIP = ["script", "style", "noscript", "svg", "template", "iframe", "object", "embed", "canvas", "form", "nav", "footer", "aside", "title", "head"];
const CLOSERS = new Map(SKIP.map((n) => [n, new RegExp(`</${n}\\s*>`, "gi")] as const));
const INLINE = new Set(["a", "span", "b", "i", "em", "strong", "u", "small", "sub", "sup", "code", "abbr", "mark", "font", "s", "q", "cite", "time", "kbd", "var", "samp", "bdi", "bdo"]);

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", ndash: "-", mdash: "-", hellip: "...", rsquo: "'", lsquo: "'", ldquo: '"', rdquo: '"', copy: "(c)", reg: "(r)", trade: "(tm)", euro: "EUR" };
const decode = (s: string): string =>
  s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, body: string) => {
    if (body[0] === "#") {
      const code = body[1] === "x" || body[1] === "X" ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
      return Number.isFinite(code) && code > 0 && code < 0x110000 ? String.fromCodePoint(code) : " ";
    }
    return ENTITIES[body.toLowerCase()] ?? whole;
  });

export function htmlToText(html: string, maxIn = 600_000): string {
  const src = html.slice(0, maxIn);
  const title = decode((/<title[^>]*>([\s\S]{0,300}?)<\/title\s*>/i.exec(src)?.[1] ?? "").replace(/<[^>]*>/g, "")).replace(/\s+/g, " ").trim();
  const parts: string[] = [];
  let i = 0;
  while (i < src.length) {
    const lt = src.indexOf("<", i);
    if (lt === -1) { parts.push(src.slice(i)); break; }
    parts.push(src.slice(i, lt));
    if (src.startsWith("<!--", lt)) {
      const end = src.indexOf("-->", lt + 4);
      if (end === -1) break;
      i = end + 3;
      continue;
    }
    const gt = src.indexOf(">", lt + 1);
    if (gt === -1) break;
    i = gt + 1;
    const tag = /^<(\/?)\s*([a-zA-Z][a-zA-Z0-9-]*)/.exec(src.slice(lt, Math.min(gt + 1, lt + 64)));
    if (!tag) { parts.push(" "); continue; }
    const name = tag[2]!.toLowerCase();
    const closer = CLOSERS.get(name);
    if (closer && !tag[1] && src[gt - 1] !== "/") {
      closer.lastIndex = i;
      const m = closer.exec(src);
      if (!m) break; /* never closed: the rest of the page is inside it */
      i = m.index + m[0].length;
      continue;
    }
    parts.push(INLINE.has(name) ? "" : name === "br" || name === "hr" || /^(?:p|div|section|article|li|ul|ol|h[1-6]|tr|table|blockquote|pre|main|figure|figcaption|dd|dt)$/.test(name) ? "\n" : " ");
  }
  const body = decode(parts.join("")).replace(/[ \t\f\v\u00a0]+/g, " ").replace(/ ?\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  return title ? `${title}\n\n${body}` : body;
}

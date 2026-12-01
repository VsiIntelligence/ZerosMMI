/**
 * Report exports without new dependencies: DOCX is built with jszip (already a dependency), PDF with a small built-in writer
 * (Helvetica, WinAnsi, automatic wrapping and pagination; source URLs are printed in full).
 */

import JSZip from "jszip";

type Block = { kind: "h1" | "h2" | "h3" | "p" | "li" | "li2"; text: string };

/** Turns our report Markdown into simple blocks; links become "text (url)". */
export function mdBlocks(md: string): Block[] {
  const out: Block[] = [];
  for (const raw of md.split("\n")) {
    const line = raw.replace(/\r/g, "");
    if (!line.trim()) continue;
    const plain = (t: string) => t.replace(/\*\*([^*]+)\*\*/g, "$1").replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, (_, a: string, u: string) => (/^\d+$/.test(a) ? `[${a}]` : `${a} (${u})`));
    if (line.startsWith("### ")) out.push({ kind: "h3", text: plain(line.slice(4)) });
    else if (line.startsWith("## ")) out.push({ kind: "h2", text: plain(line.slice(3)) });
    else if (line.startsWith("# ")) out.push({ kind: "h1", text: plain(line.slice(2)) });
    else if (/^\s{2,}- /.test(line)) out.push({ kind: "li2", text: plain(line.replace(/^\s+- /, "")) });
    else if (/^- /.test(line)) out.push({ kind: "li", text: plain(line.slice(2)) });
    else if (/^\d+\. /.test(line)) out.push({ kind: "li", text: plain(line) });
    else out.push({ kind: "p", text: plain(line) });
  }
  return out;
}

const xml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export async function reportDocx(md: string): Promise<Uint8Array> {
  const zip = new JSZip();
  const style: Record<Block["kind"], string> = { h1: "Title", h2: "Heading1", h3: "Heading2", p: "Normal", li: "ListParagraph", li2: "ListParagraph" };
  const paras = mdBlocks(md).map((b) => {
    const indent = b.kind === "li" ? '<w:ind w:left="360"/>' : b.kind === "li2" ? '<w:ind w:left="720"/>' : "";
    const bullet = b.kind === "li" ? "• " : b.kind === "li2" ? "– " : "";
    return `<w:p><w:pPr><w:pStyle w:val="${style[b.kind]}"/>${indent}</w:pPr><w:r><w:t xml:space="preserve">${xml(bullet + b.text)}</w:t></w:r></w:p>`;
  });
  zip.file("[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>`);
  zip.file("_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>`);
  zip.file("word/_rels/document.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`);
  const st = (id: string, name: string, size: number, bold: boolean) => `<w:style w:type="paragraph" w:styleId="${id}"><w:name w:val="${name}"/><w:pPr><w:spacing w:before="${bold ? 240 : 0}" w:after="120"/></w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>${bold ? "<w:b/>" : ""}<w:sz w:val="${size}"/></w:rPr></w:style>`;
  zip.file("word/styles.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">${st("Normal", "Normal", 22, false)}${st("Title", "Title", 36, true)}${st("Heading1", "heading 1", 28, true)}${st("Heading2", "heading 2", 24, true)}${st("ListParagraph", "List Paragraph", 22, false)}</w:styles>`);
  zip.file("word/document.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${paras.join("")}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>`);
  return zip.generateAsync({ type: "uint8array" });
}

/* ------------------------------------------------------------------ PDF */

// Helvetica widths (1/1000 em) for ASCII 32..126.
const HW = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584];
const width = (s: string, size: number) => [...s].reduce((w, ch) => w + (HW[ch.charCodeAt(0) - 32] ?? 556), 0) * size / 1000;

/** Maps text to WinAnsi-safe characters. */
const ansi = (s: string) => s.replace(/[“”]/g, '"').replace(/[‘’]/g, "'").replace(/[–—]/g, "-").replace(/…/g, "...").replace(/•/g, "-").replace(/·/g, "-").replace(/[^\x20-\x7e]/g, "?");
const esc = (s: string) => s.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");

export function wrap(text: string, size: number, maxW: number): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (width(next, size) <= maxW) { cur = next; continue; }
    if (cur) lines.push(cur);
    if (width(w, size) <= maxW) { cur = w; continue; }
    let piece = ""; // hard-break a very long token (URLs)
    for (const ch of w) { if (width(piece + ch, size) > maxW) { lines.push(piece); piece = ""; } piece += ch; }
    cur = piece;
  }
  if (cur) lines.push(cur);
  return lines;
}

export function reportPdf(md: string): Uint8Array {
  const W = 595, H = 842, M = 56, maxW = W - 2 * M;
  const spec: Record<Block["kind"], { size: number; bold: boolean; indent: number; gap: number }> = {
    h1: { size: 18, bold: true, indent: 0, gap: 10 }, h2: { size: 14, bold: true, indent: 0, gap: 10 }, h3: { size: 12, bold: true, indent: 0, gap: 6 },
    p: { size: 10, bold: false, indent: 0, gap: 4 }, li: { size: 10, bold: false, indent: 12, gap: 2 }, li2: { size: 9, bold: false, indent: 26, gap: 2 },
  };
  const pages: string[][] = [[]];
  let y = H - M;
  for (const b of mdBlocks(md)) {
    const s = spec[b.kind];
    const lines = wrap(ansi((b.kind === "li" ? "- " : b.kind === "li2" ? "- " : "") + b.text), s.size, maxW - s.indent);
    y -= s.gap;
    for (const line of lines) {
      if (y - s.size < M) { pages.push([]); y = H - M; }
      y -= s.size * 1.3;
      pages[pages.length - 1]!.push(`BT /${s.bold ? "F2" : "F1"} ${s.size} Tf ${M + s.indent} ${y.toFixed(1)} Td (${esc(line)}) Tj ET`);
    }
  }
  const objs: string[] = [];
  objs.push("<< /Type /Catalog /Pages 2 0 R >>");
  objs.push(""); // pages, filled below
  objs.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>");
  objs.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>");
  const kids: number[] = [];
  for (const p of pages) {
    const content = p.join("\n");
    objs.push(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`);
    const contentId = objs.length;
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${contentId} 0 R >>`);
    kids.push(objs.length);
  }
  objs[1] = `<< /Type /Pages /Kids [${kids.map((k) => `${k} 0 R`).join(" ")}] /Count ${kids.length} >>`;
  objs.push(`<< /Producer (Zeros Deep Research) /Title (Research report) /CreationDate (D:${new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14)}Z) >>`);
  const infoId = objs.length;
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objs.forEach((o, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R /Info ${infoId} 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(out); // ASCII only, so byte offsets equal string offsets
}

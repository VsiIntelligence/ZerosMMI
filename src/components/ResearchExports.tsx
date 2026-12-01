import { useState } from "react";
import { FileDown } from "lucide-react";

/** Download buttons for a Deep Research report: Markdown, Word and PDF, all built in the browser. */
export function ResearchExports({ markdown, title }: { markdown: string; title: string }) {
  const [busy, setBusy] = useState<string | null>(null);
  const name = (title || "research").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "research";
  const save = (bytes: BlobPart, type: string, ext: string) => {
    const url = URL.createObjectURL(new Blob([bytes], { type }));
    const a = document.createElement("a");
    a.href = url; a.download = `${name}.${ext}`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  };
  const run = async (kind: "md" | "docx" | "pdf") => {
    setBusy(kind);
    try {
      if (kind === "md") save(markdown, "text/markdown", "md");
      else {
        const ex = await import("@/lib/deep/export");
        if (kind === "docx") save((await ex.reportDocx(markdown)) as BlobPart, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx");
        else save(ex.reportPdf(markdown) as BlobPart, "application/pdf", "pdf");
      }
    } finally { setBusy(null); }
  };
  return (
    <div className="flex flex-wrap gap-2 pt-1" role="group" aria-label="Download report">
      {(["md", "docx", "pdf"] as const).map((k) => (
        <button key={k} type="button" disabled={!!busy} onClick={() => void run(k)} className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.05] px-3 py-1.5 text-[12px] font-medium text-white/85 hover:bg-white/10 disabled:opacity-50">
          <FileDown className="h-3.5 w-3.5" aria-hidden="true" />
          {busy === k ? "Preparing…" : k === "md" ? "Markdown" : k === "docx" ? "Word" : "PDF"}
        </button>
      ))}
    </div>
  );
}

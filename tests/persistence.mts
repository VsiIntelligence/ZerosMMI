/**
 * What survives a reload: pictures whose browser-only link is dead are not saved as if they still worked, a failed upload is retried
 * instead of losing the picture, and a very long chat is read in pages so its newest messages are never cut off.
 */
import { withRetries } from "../src/lib/retry.ts";
import { fetchAllPages } from "../src/lib/paginate.ts";
import { MAX_INLINE_DATA_URL, persistableAttachment } from "../src/lib/attachment-persist.ts";
import { buildLedger } from "../src/lib/artifact-ledger.ts";
import { rememberedArtifacts } from "../src/lib/artifact-memory.ts";
import type { ChatAttachment } from "../src/lib/chat-attachments.ts";

let pass = 0, fail = 0;
const check = (name: string, ok: boolean, detail = "") => { if (ok) pass++; else fail++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  [${detail.slice(0, 240)}]` : ""}`); };
const section = (s: string) => console.log(`\n== ${s}`);
const noWait = async () => {};

section("Saving a picture");
const img = (src: string, extra: Partial<Extract<ChatAttachment, { kind: "image" }>> = {}): ChatAttachment => ({ kind: "image", src, prompt: "a red barn", ...extra });
const kept = (a: ChatAttachment) => persistableAttachment(a) as Extract<ChatAttachment, { kind: "image" }>;
check("a blob: link is not saved (it is dead after a reload); the storage path and the prompt are", kept(img("blob:abc", { storagePath: "u/c/x.png" })).src === "" && kept(img("blob:abc", { storagePath: "u/c/x.png" })).storagePath === "u/c/x.png" && kept(img("blob:abc", { storagePath: "u/c/x.png" })).prompt === "a red barn");
check("a picture that never reached storage is saved with its prompt and no dead link", kept(img("blob:abc")).src === "" && kept(img("blob:abc")).prompt === "a red barn");
check("a large data: URL is not stored in the message row", kept(img(`data:image/png;base64,${"A".repeat(MAX_INLINE_DATA_URL)}`, { storagePath: "p" })).src === "");
check("a small data: URL and an https link are kept as they are", kept(img("data:image/png;base64,AAAA")).src === "data:image/png;base64,AAAA" && kept(img("https://example.test/a.png")).src === "https://example.test/a.png");
const song: ChatAttachment = { kind: "song", spec: { title: "T", bpm: 100, durationSec: 60, lyrics: [] } as never };
check("other attachments pass through untouched", persistableAttachment(song) === song && persistableAttachment(null) === null && persistableAttachment(undefined) === null);
check("the original attachment object is never modified", (() => { const a = img("blob:abc"); persistableAttachment(a); return (a as { src: string }).src === "blob:abc"; })());
const reloaded = [{ attachment: persistableAttachment(img("blob:abc")) }];
check("after a reload the lost picture is still LISTED by the ledger (with its prompt) but is not offered for editing", buildLedger(reloaded as never)[0]?.available === false && buildLedger(reloaded as never)[0]?.title.includes("red barn") === true && rememberedArtifacts(reloaded, "image").length === 0);
const restored = [{ attachment: { ...persistableAttachment(img("blob:abc", { storagePath: "u/c/x.png" }))!, src: "https://signed.test/x.png" } as ChatAttachment }];
check("a picture that reached storage is signed again after a reload and is editable", buildLedger(restored as never)[0]?.available === true && rememberedArtifacts(restored, "image").length === 1);

section("Retrying an upload");
{
  let calls = 0;
  const waits: number[] = [];
  const out = await withRetries(async () => { calls++; if (calls < 3) throw new Error("network"); return "ok"; }, { tries: 3, delaysMs: [500, 1500], sleep: async (ms) => { waits.push(ms); } });
  check("it succeeds on the third attempt, waiting 500 ms then 1,500 ms", out === "ok" && calls === 3 && waits.join() === "500,1500", `${calls} ${waits}`);
}
{
  let calls = 0;
  const err = await withRetries(async () => { calls++; throw new Error(`fail ${calls}`); }, { tries: 3, sleep: noWait }).catch((e) => e as Error);
  check("when every attempt fails the LAST error is thrown, after exactly three attempts", err instanceof Error && err.message === "fail 3" && calls === 3);
}
{
  let calls = 0;
  await withRetries(async () => { calls++; throw new Error("fatal"); }, { tries: 5, sleep: noWait, shouldRetry: () => false }).catch(() => undefined);
  check("shouldRetry can stop at once", calls === 1);
}
{
  const waits: number[] = [];
  await withRetries(async () => { throw new Error("x"); }, { tries: 4, sleep: async (ms) => { waits.push(ms); } }).catch(() => undefined);
  check("without delays the wait doubles from 400 ms", waits.join() === "400,800,1600", waits.join());
}
check("a first-try success never waits", await withRetries(async () => 7, { sleep: async () => { throw new Error("should not sleep"); } }) === 7);
check("tries below 1 still runs once", await withRetries(async () => "x", { tries: 0 }) === "x");

section("Reading a long chat in pages");
const rows = Array.from({ length: 1234 }, (_, i) => ({ id: i }));
{
  const seen: [number, number][] = [];
  const all = await fetchAllPages(async (from, to) => { seen.push([from, to]); return rows.slice(from, to + 1); }, 500);
  check("1,234 messages arrive complete and in order (the old single request stopped at 1,000)", all.length === 1234 && all[0]!.id === 0 && all.at(-1)!.id === 1233 && all.every((r, i) => r.id === i));
  check("it asks for 0-499, 500-999 and 1000-1499", JSON.stringify(seen) === JSON.stringify([[0, 499], [500, 999], [1000, 1499]]), JSON.stringify(seen));
}
check("a short chat takes ONE request", await (async () => { let n = 0; await fetchAllPages(async () => { n++; return rows.slice(0, 10); }, 500); return n === 1; })());
check("an exact multiple of the page size ends on an empty page", await (async () => { let n = 0; const r = await fetchAllPages(async (f, t) => { n++; return rows.slice(f, Math.min(t + 1, 1000)); }, 500); return r.length === 1000 && n === 3; })());
check("an empty chat is an empty list", (await fetchAllPages(async () => [], 500)).length === 0);
check("an error in any page is not swallowed", await fetchAllPages(async (f) => { if (f > 0) throw new Error("page 2 failed"); return rows.slice(0, 500); }, 500).then(() => false, (e) => /page 2 failed/.test(String(e))));
check("a runaway source stops at the page cap", await (async () => { let n = 0; await fetchAllPages(async () => { n++; return rows.slice(0, 500); }, 500, 7); return n === 7; })());

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);

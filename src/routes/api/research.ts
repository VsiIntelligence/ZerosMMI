import { createFileRoute } from "@tanstack/react-router";
import { WEIGHTS } from "@/lib/billing.server";
import { charge, requireAccess } from "@/lib/access.server";
import { runDeepResearch, type ResearchEvent } from "@/lib/deep/research.server";

/**
 * POST /api/research { question, skipClarify? } -> text/event-stream of ResearchEvent JSON lines.
 * One deep research run costs WEIGHTS.research units; it is refunded when nothing could be produced.
 */
export const Route = createFileRoute("/api/research")({
  server: {
    handlers: {
      POST: async ({ request }) => {
        const gate = await requireAccess(request);
        if (!gate.ok) return gate.response;
        let body: { question?: string; skipClarify?: boolean } = {};
        try { body = (await request.json()) as typeof body; } catch { return Response.json({ error: "Send JSON: { question }" }, { status: 400 }); }
        const question = typeof body.question === "string" ? body.question.trim().slice(0, 2000) : "";
        if (question.length < 4) return Response.json({ error: "Question required" }, { status: 400 });
        const paid = await charge(gate.access, WEIGHTS.research);
        if (!paid.ok) return paid.response;

        const enc = new TextEncoder();
        const stream = new ReadableStream<Uint8Array>({
          async start(controller) {
            const send = (e: ResearchEvent) => { try { controller.enqueue(enc.encode(`data: ${JSON.stringify(e)}\n\n`)); } catch { /* client left */ } };
            const ping = setInterval(() => { try { controller.enqueue(enc.encode(": keep-alive\n\n")); } catch { /* closed */ } }, 15000);
            try {
              const report = await runDeepResearch(question, send, { allowClarify: !body.skipClarify, budgetMs: 170_000 });
              if (!report) await paid.refund();
            } catch (error) {
              await paid.refund();
              send({ type: "error", message: error instanceof Error ? error.message.slice(0, 300) : "Research failed" });
            } finally {
              clearInterval(ping);
              try { controller.enqueue(enc.encode("data: [DONE]\n\n")); controller.close(); } catch { /* closed */ }
            }
          },
        });
        return new Response(stream, { headers: { "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store", "X-Usage": paid.usage } });
      },
    },
  },
});

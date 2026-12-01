import type { ChatAttachment } from "@/lib/chat-attachments";

/** The largest inline `data:` picture that may be saved in the message row; anything bigger lives in storage only. */
export const MAX_INLINE_DATA_URL = 200_000;

/**
 * The attachment as it is saved with its message. A picture's `src` is a browser-only `blob:` link that is dead after a reload (a
 * large `data:` URL would bloat the row), so it is not saved: the picture is found again through its `storagePath`. A picture that
 * never reached storage is saved with its prompt only, so the chat still remembers what it was and honestly lists it as unavailable
 * instead of keeping a link that points at nothing.
 */
export function persistableAttachment(a: ChatAttachment | null | undefined): ChatAttachment | null {
  if (!a) return null;
  if (a.kind !== "image") return a;
  const src = a.src ?? "";
  if (src.startsWith("blob:") || (src.startsWith("data:") && src.length > MAX_INLINE_DATA_URL)) return { ...a, src: "" };
  return a;
}

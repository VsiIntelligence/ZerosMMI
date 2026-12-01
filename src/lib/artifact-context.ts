/**
 * The artifact ledger for the turn that is being sent. The chat page sets it when a turn starts (from every artifact built so far in
 * the chat, plus the full content of what the request points at) and `streamChat` sends it with every model call of that turn. A
 * website build makes many calls, so each of them knows what already exists. It is cleared when the turn ends, so one chat's ledger
 * can never leak into another.
 */
let current = "";

export function setArtifactContext(text: string): void {
  current = typeof text === "string" ? text : "";
}

export function getArtifactContext(): string {
  return current;
}

export function clearArtifactContext(): void {
  current = "";
}

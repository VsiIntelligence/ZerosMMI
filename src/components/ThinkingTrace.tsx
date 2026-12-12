import { useEffect, useState } from "react";
import type { ZeroMode } from "@/lib/zeros";

type Props = {
  mode?: ZeroMode | undefined;
  status?: string | null | undefined;
  /** Only true while a response is being generated. Never show when idle. */
  active?: boolean | undefined;
};

const WAITING: Record<string, string[]> = {
  chat: ["Reviewing your request…", "Connecting the relevant ideas…", "Preparing a clear response…"],
  search: ["Searching current sources…", "Comparing relevant sources…", "Checking key details…"],
  image: ["Composing the visual…", "Refining light and composition…", "Balancing the final details…"],
  model: ["Building the geometry…", "Refining the model structure…", "Checking the final form…"],
  music: ["Developing the musical direction…", "Arranging the composition…", "Refining the mix…"],
  web: ["Structuring the interface…", "Refining the layout…", "Checking the interactions…"],
  video: ["Planning the sequence…", "Rendering the next frames…", "Refining the final sequence…"],
};
const GENERIC = /^(thinking|sculpting|composing|understanding|loading chat|preparing)/i;

export default function ThinkingTrace({ active = false, status, mode }: Props) {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setTick((t) => t + 1), 5200);
    return () => window.clearInterval(id);
  }, [active]);
  if (!active) return null;
  const lines = WAITING[mode ?? "chat"] ?? WAITING.chat!;
  const shown = !status || GENERIC.test(status) ? lines[tick % lines.length] : status;

  return (
    <div className="zeros-thinking" role="status" aria-live="polite" aria-label={shown || "Thinking"}>
      <span aria-hidden="true" className="zeros-thinking-orb" />
      <span className="zeros-thinking-label">Working</span>
      <span aria-hidden="true" className="zeros-thinking-dots"><i /><i /><i /></span>
      {shown ? <span className="zeros-thinking-status-text">{shown}</span> : null}
    </div>
  );
}

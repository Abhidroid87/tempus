// Next to Apply / Discard: keep talking about the proposal instead ("good, but Thursday"). Tempus sees what
// it proposed and answers with a revised version that replaces it.
import { MessageCircle } from "lucide-react";
import { Button } from "./ui";

export const TALK_STARTERS = ["I like it, but at a different time: ", "Make it shorter", "Not today, maybe ", "Why this?"];

export function TalkMore({ onTalk, busy }: { onTalk: (prefill: string) => void; busy?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Button size="sm" variant="outline" disabled={busy} onClick={() => onTalk("I like it, but ")}>
        <MessageCircle size={13} /> Talk more
      </Button>
      {TALK_STARTERS.map((s) => (
        <button key={s} type="button" disabled={busy} onClick={() => onTalk(s)}
          className="rounded-full border border-line px-2.5 py-0.5 text-[11px] text-muted transition hover:border-accent/40 hover:text-ink">
          {s.replace(/[: ]+$/, "")}
        </button>
      ))}
    </div>
  );
}

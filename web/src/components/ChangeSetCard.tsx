import { ArrowRight, Check } from "lucide-react";
import { useState } from "react";
import type { ChangeSet } from "../api";
import { api, hm } from "../api";
import { areaColor } from "../lib/areas";
import { TalkMore } from "./TalkMore";
import { Button, cn } from "./ui";

// What the side bot proposes for this task: rows you can untick, the consequence for your day, and a
// before/after of its next blocks. Nothing changes until Apply.
export function ChangeSetCard({ taskId, applyPath, commentId, cs, area, onApplied, onTalk }: {
  taskId?: number; applyPath?: string; commentId: number; cs: ChangeSet; area?: string; onApplied: () => void;
  onTalk?: (prefill: string) => void;
}) {
  const [picked, setPicked] = useState<string[]>(cs.rows.map((r) => r.id));
  const [status, setStatus] = useState(cs.status);
  const [busy, setBusy] = useState(false);
  const send = (discard: boolean) => {
    setBusy(true);
    const idKey = applyPath === "/finance/chat/apply" ? "message_id" : "comment_id";
    api(applyPath ?? `/tasks/${taskId}/chat/apply`, { json: { [idKey]: commentId, rows: picked, discard } })
      .then(() => { setStatus(discard ? "discarded" : "applied"); onApplied(); }).finally(() => setBusy(false));
  };
  const c = areaColor(area);
  const day = (iso: string) => new Date(iso).toLocaleDateString([], { weekday: "short" });
  return (
    <div className="rise mt-2 space-y-2 rounded-xl border border-line bg-paper p-2.5 text-ink">
      <p className="text-[11px] font-medium uppercase tracking-wide text-muted">
        {{ proposed: "Proposed changes", applied: "Applied", discarded: "Discarded", revised: "Replaced by a newer proposal" }[status]}
      </p>
      {cs.rows.map((r) => (
        <label key={r.id} className={cn("flex items-start gap-2 text-sm", status !== "proposed" && "text-muted")}>
          <input type="checkbox" className="mt-1 accent-[var(--color-accent)]" disabled={status !== "proposed"}
            checked={status === "proposed" ? picked.includes(r.id) : (cs.applied ?? []).includes(r.id) || status === "applied"}
            onChange={(e) => setPicked((p) => (e.target.checked ? [...p, r.id] : p.filter((x) => x !== r.id)))} />
          <span>{r.label}</span>
        </label>
      ))}
      {((cs.before?.length ?? 0) > 0 || (cs.after?.length ?? 0) > 0) && (
        <div className="flex items-center gap-2 rounded-lg bg-wash px-2 py-1.5 text-xs">
          <span className="text-muted">{cs.before?.[0] ? `${day(cs.before![0].start_at)} ${hm(cs.before![0].start_at)}` : "no block"}</span>
          <ArrowRight size={12} className="text-muted" />
          <span className="rounded px-1.5 py-0.5 font-medium text-white" style={{ background: c }}>
            {cs.after?.[0] ? `${day(cs.after![0].start_at)} ${hm(cs.after![0].start_at)}` : "off the plan"}
          </span>
        </div>
      )}
      {cs.consequence && <p className="text-xs text-muted">{cs.consequence}</p>}
      {status === "proposed" && (
        <div className="flex gap-2">
          <Button size="sm" variant="primary" disabled={busy || picked.length === 0} onClick={() => send(false)}><Check size={13} /> Apply</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => send(true)}>Discard</Button>
        </div>
      )}
      {status === "proposed" && onTalk && <TalkMore busy={busy} onTalk={onTalk} />}
    </div>
  );
}

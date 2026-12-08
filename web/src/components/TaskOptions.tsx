import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import type { TaskOption } from "../api";
import { api, hm } from "../api";
import { cn } from "./ui";

// The choices the AI offered when you were stuck; one tap applies it and replans around it.
export function TaskOptions({ taskId, commentId, options, onApplied }: {
  taskId: number; commentId: number; options: TaskOption[]; onApplied: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const chosen = options.find((o) => o.chosen);
  return (
    <div className="mt-2 space-y-1.5">
      {options.map((o) => (
        <button key={o.key} disabled={!!chosen || !!busy}
          onClick={() => {
            setBusy(o.key);
            api<{ summary: string; next_block: string | null }>(`/tasks/${taskId}/chat/option`, { json: { comment_id: commentId, key: o.key } })
              .then((r) => { setResult(r.summary + (r.next_block ? ` · next block ${hm(r.next_block)}` : "")); onApplied(); })
              .finally(() => setBusy(null));
          }}
          className={cn("block w-full rounded-aw border px-3 py-2 text-left text-ink transition",
            o.chosen ? "border-accent bg-accent/10" : "border-line bg-paper hover:border-accent disabled:opacity-60")}>
          <span className="flex items-center gap-1.5 text-sm font-medium">{o.chosen && <CheckCircle2 size={14} className="text-accent" />}{o.label}</span>
          {o.detail && <span className="block text-xs text-muted">{o.detail}</span>}
        </button>
      ))}
      {result && <p className="text-xs text-muted">{result}</p>}
    </div>
  );
}

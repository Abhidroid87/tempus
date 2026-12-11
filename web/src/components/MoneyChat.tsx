import { PiggyBank, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ChangeSet } from "../api";
import { api } from "../api";
import { ChangeSetCard } from "./ChangeSetCard";
import { MicButton } from "./MicButton";
import { Button, Card, ErrorText, Input, cn } from "./ui";

interface Msg { id: number; role: "user" | "assistant"; body: string; change_set: ChangeSet | null; advice: string[]; created_at: string }

// Talk about money like with a friend who's good with it: it asks what it needs, then proposes what to
// log, a cut and a savings goal, with advice tied to your own numbers. Apply logs it.
export function MoneyChat({ onChanged, className }: { onChanged: () => void; className?: string }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const load = () => api<Msg[]>("/finance/chat").then(setMsgs).catch(() => undefined);
  useEffect(() => { void load(); }, []);
  useEffect(() => { void end.current?.scrollIntoView({ block: "nearest" }); }, [msgs.length, busy]);
  const send = async () => {
    const body = text.trim();
    if (!body) return;
    setBusy(true); setError(null); setText("");
    setMsgs((m) => [...m, { id: -Date.now(), role: "user", body, change_set: null, advice: [], created_at: new Date().toISOString() }]);
    try { await api("/finance/chat", { json: { body } }); await load(); }
    catch (e) { setError((e as Error).message); setText(body); } finally { setBusy(false); }
  };
  return (
    <Card className={cn("flex h-[620px] flex-col p-0", className)}>
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <span className="grid h-6 w-6 place-items-center rounded-lg bg-a-money/15 text-a-money"><PiggyBank size={14} /></span>
          AI Money Coach
        </p>
        <span className="text-[11px] text-muted">Proposes edits · Apply to save</span>
      </div>
      <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
        {msgs.length === 0 && (
          <div className="space-y-2 text-xs text-muted">
            <p className="leading-relaxed">Tell Tempus what's happening (eating out, a bill coming, a savings target). It asks what it needs and simulates goal impact before saving.</p>
            <div className="space-y-1.5 pt-1">
              {["I've been eating out a lot these days", "I want to save for model tokens", "Where is my money going this month?"].map((s) => (
                <button key={s} onClick={() => setText(s)} className="block rounded-xl border border-line bg-surface-2 px-3 py-1.5 text-left text-ink/90 transition hover:border-accent/40 hover:bg-hover">{s}</button>
              ))}
            </div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={cn("max-w-[92%] rounded-2xl px-3.5 py-2.5 text-sm", m.role === "assistant" ? "border border-line/60 bg-surface-2" : "ml-auto bg-accent text-on-accent")}>
            <p className="whitespace-pre-wrap leading-relaxed">{m.body}</p>
            {m.advice.length > 0 && (
              <ul className="mt-2 space-y-1 rounded-xl border border-line/50 bg-paper p-2.5 text-xs text-ink">
                {m.advice.map((a, i) => <li key={i} className="flex gap-1.5"><span className="text-a-money">●</span>{a}</li>)}
              </ul>
            )}
            {m.change_set && (
              <ChangeSetCard applyPath="/finance/chat/apply" commentId={m.id} cs={m.change_set} area="money" onTalk={setText}
                onApplied={() => { void load(); onChanged(); }} />
            )}
          </div>
        ))}
        {busy && <div className="ai-aura rounded-xl px-3 py-2 text-xs text-muted">Looking at your numbers…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <MicButton onText={setText} />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. I spend too much on food delivery" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </Card>
  );
}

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
export function MoneyChat({ onChanged }: { onChanged: () => void }) {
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
    <Card className="flex max-h-[560px] flex-col p-0">
      <p className="flex items-center gap-1.5 border-b border-line px-4 py-2.5 text-sm font-medium"><PiggyBank size={15} className="text-a-money" /> Talk about money</p>
      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {msgs.length === 0 && (
          <div className="space-y-1.5 text-xs text-muted">
            <p>Tell it what's going on; it asks what it needs, then suggests what to change.</p>
            {["I've been eating out a lot these days", "I want to save for model tokens", "Where is my money going this month?"].map((s) => (
              <button key={s} onClick={() => setText(s)} className="block rounded-full border border-line px-2.5 py-1 hover:bg-hover">{s}</button>
            ))}
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={cn("max-w-[92%] rounded-xl px-3 py-2 text-sm", m.role === "assistant" ? "bg-wash" : "ml-auto bg-ink text-paper")}>
            <p className="whitespace-pre-wrap">{m.body}</p>
            {m.advice.length > 0 && (
              <ul className="mt-2 space-y-1 rounded-lg bg-paper p-2 text-xs text-ink">
                {m.advice.map((a, i) => <li key={i} className="flex gap-1.5"><span className="text-a-money">●</span>{a}</li>)}
              </ul>
            )}
            {m.change_set && (
              <ChangeSetCard applyPath="/finance/chat/apply" commentId={m.id} cs={m.change_set} area="money"
                onApplied={() => { void load(); onChanged(); }} />
            )}
          </div>
        ))}
        {busy && <div className="ai-aura rounded-lg px-3 py-2 text-xs text-muted">Looking at your numbers…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-2.5" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <MicButton onText={setText} />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. I spend too much on food delivery" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </Card>
  );
}

import { ArrowLeft, BookOpen, Pause, Play, Send, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { GoalDetail, Journal } from "../api";
import { api, hm, pct, today } from "../api";
import { AreaPicker } from "../components/AreaPicker";
import { ChangeSetCard } from "../components/ChangeSetCard";
import { Cover } from "../components/Cover";
import { MicButton } from "../components/MicButton";
import { PracticeRow } from "../components/SlotsGrid";
import { Button, Card, ErrorText, Input, Textarea, cn } from "../components/ui";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

// A long-term goal as a page: its recurring slot (edit time, length, days, or pause it), the lessons you
// work on inside it, today's journal, and a conversation with the AI about THIS goal (propose, then Apply).
export function GoalPage({ slug, onChanged, onBack }: { slug: string; onChanged: () => void; onBack: () => void }) {
  const [g, setG] = useState<GoalDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api<GoalDetail>(`/goals/${slug}/detail`).then(setG).catch((e) => setError(e.message));
  useEffect(() => { void load(); }, [slug]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!g) return <div className="p-6"><ErrorText error={error} /></div>;
  const patch = (body: Record<string, unknown>) =>
    api<GoalDetail>(`/goals/${slug}`, { method: "PATCH", json: body }).then((d) => { setG(d); onChanged(); }).catch((e) => setError(e.message));
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0 space-y-5">
        <div className="flex items-center gap-2">
          <button onClick={onBack} className="rounded-lg p-1 text-muted hover:bg-hover" aria-label="Back"><ArrowLeft size={18} /></button>
          <span className="rounded-full bg-goal/15 px-2.5 py-0.5 text-xs font-medium text-goal">Long-term goal</span>
          {g.status === "paused" && <span className="rounded-full bg-wash px-2.5 py-0.5 text-xs text-muted">paused</span>}
          <span className="ml-auto text-sm text-muted">On track: <b className="text-ink">{pct(g.odds.p_hit_target)}</b></span>
        </div>
        <div className="relative">
          <Cover title={g.title} area={g.area} className="h-36" />
          <h1 className="absolute bottom-3 left-4 right-4 font-display text-3xl leading-tight drop-shadow-sm">{g.title}</h1>
        </div>
        <AreaPicker area={g.area} onChange={(area) => patch({ area })} />
        <Input defaultValue={g.why} placeholder="Why does this matter to you?" className="text-muted"
          onBlur={(e) => e.target.value !== g.why && patch({ why: e.target.value })} />
        <ErrorText error={error} />
        <SlotEditor g={g} onSave={patch} />
        <section className="space-y-2">
          <h2 className="text-sm font-medium">Working on inside this goal</h2>
          {g.lessons.length === 0 && <p className="text-sm text-muted">Nothing specific yet. Ask in the chat (“add scales”) or tell Tempus what you want to learn next.</p>}
          <ul className="space-y-1.5">{g.lessons.map((l) => <PracticeRow key={l.id} item={l} onChanged={() => { void load(); onChanged(); }} />)}</ul>
        </section>
        <JournalCard slug={g.slug} />
      </div>
      <aside className="space-y-4">
        <Card className="space-y-2 p-4 text-sm">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Next sessions</p>
          {g.upcoming.length === 0 && <p className="text-muted">None planned.</p>}
          {g.upcoming.map((b) => (
            <p key={b.id} className="flex justify-between"><span>{new Date(b.start_at).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>
              <span className="tabular-nums">{hm(b.start_at)}–{hm(b.end_at)}</span></p>
          ))}
        </Card>
        <GoalChat g={g} onChange={(d) => { setG(d); onChanged(); }} />
      </aside>
    </div>
  );
}

function SlotEditor({ g, onSave }: { g: GoalDetail; onSave: (b: Record<string, unknown>) => void }) {
  const [start, setStart] = useState(g.slot?.start ?? "18:30");
  const [minutes, setMinutes] = useState(g.slot?.minutes ?? 30);
  const [days, setDays] = useState<string[]>(g.slot?.days ?? DAYS);
  useEffect(() => { setStart(g.slot?.start ?? "18:30"); setMinutes(g.slot?.minutes ?? 30); setDays(g.slot?.days ?? DAYS); }, [g.slot]);
  const dirty = start !== g.slot?.start || minutes !== g.slot?.minutes || days.join() !== (g.slot?.days ?? []).join();
  return (
    <Card className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium">Your slot</h2>
        <Button size="sm" variant="ghost" onClick={() => onSave({ status: g.status === "paused" ? "active" : "paused" })}>
          {g.status === "paused" ? <><Play size={13} /> Resume</> : <><Pause size={13} /> Pause goal</>}
        </Button>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="space-y-1 text-xs text-muted">Starts<Input type="time" value={start} onChange={(e) => setStart(e.target.value)} className="w-32" /></label>
        <label className="space-y-1 text-xs text-muted">Minutes<Input type="number" min={10} max={240} step={5} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} className="w-24" /></label>
        <div className="space-y-1 text-xs text-muted">Days
          <div className="flex gap-1">
            {DAYS.map((d) => (
              <button key={d} onClick={() => setDays((x) => (x.includes(d) ? x.filter((y) => y !== d) : [...x, d]))}
                className={cn("h-9 w-9 rounded-xl border text-xs capitalize transition", days.includes(d) ? "border-goal bg-goal text-white" : "border-line hover:bg-hover")}>
                {d.slice(0, 2)}
              </button>
            ))}
          </div>
        </div>
        <Button variant="primary" disabled={!dirty || days.length === 0} onClick={() => onSave({ start, minutes, days })}>Save slot</Button>
      </div>
      <p className="text-xs text-muted">Tempus may slide a session up to {g.slot?.flex_min ?? 60} min to fit your day; it never drops one.</p>
    </Card>
  );
}

function JournalCard({ slug }: { slug: string }) {
  const [j, setJ] = useState<Journal | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => { api<Journal>(`/goals/${slug}/journal/${today()}`).then(setJ).catch(() => undefined); }, [slug]);
  if (!j) return null;
  return (
    <Card className="space-y-2">
      <h2 className="flex items-center gap-1.5 text-sm font-medium"><BookOpen size={14} /> Today's journal</h2>
      <Textarea placeholder="What I did today" value={j.did_today} onChange={(e) => { setJ({ ...j, did_today: e.target.value }); setSaved(false); }} />
      <Textarea placeholder="Next time I want to…" value={j.next_ideas} onChange={(e) => { setJ({ ...j, next_ideas: e.target.value }); setSaved(false); }} />
      <div className="flex items-center gap-2">
        <Button size="sm" onClick={() => api<Journal>(`/goals/${slug}/journal/${today()}`, { method: "PUT", json: { did_today: j.did_today, next_ideas: j.next_ideas } }).then((r) => { setJ(r); setSaved(true); })}>Save journal</Button>
        {saved && <span className="text-xs text-muted">Saved to your Obsidian journal</span>}
      </div>
    </Card>
  );
}

function GoalChat({ g, onChange }: { g: GoalDetail; onChange: (d: GoalDetail) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { void end.current?.scrollIntoView({ block: "nearest" }); }, [g.comments.length, busy]);
  const send = async () => {
    const body = text.trim();
    if (!body) return;
    setBusy(true); setError(null); setText("");
    try { onChange((await api<{ goal: GoalDetail }>(`/goals/${g.slug}/chat`, { json: { body } })).goal); }
    catch (e) { setError((e as Error).message); setText(body); } finally { setBusy(false); }
  };
  return (
    <Card className="flex max-h-[70vh] flex-col p-0">
      <p className="flex items-center gap-1.5 border-b border-line px-4 py-2.5 text-xs font-medium uppercase tracking-wide text-muted">
        <Sparkles size={12} /> Talk about this goal only
      </p>
      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {g.comments.length === 0 && (
          <div className="space-y-1.5 text-xs text-muted">
            <p>Ask anything about this goal. Try:</p>
            {["Move it to 6 am on weekdays", "What should I practise next?", "I keep skipping it, help"].map((s) => (
              <button key={s} onClick={() => setText(s)} className="block rounded-full border border-line px-2.5 py-1 hover:bg-hover">{s}</button>
            ))}
          </div>
        )}
        {g.comments.map((c) => (
          <div key={c.id} className={cn("max-w-[90%] rounded-xl px-3 py-2 text-sm", c.source === "ai" ? "bg-wash" : "ml-auto bg-ink text-paper")}>
            <p className="whitespace-pre-wrap">{c.body}</p>
            {c.source === "ai" && c.change_set && (
              <ChangeSetCard applyPath={`/goals/${g.slug}/chat/apply`} commentId={c.id} cs={c.change_set} area={g.area}
                onApplied={() => void api<GoalDetail>(`/goals/${g.slug}/detail`).then(onChange)} onTalk={setText} />
            )}
          </div>
        ))}
        {busy && <div className="ai-aura rounded-lg px-3 py-2 text-xs text-muted">Thinking about “{g.title}”…</div>}
        <ErrorText error={error} />
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-2.5" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <MicButton onText={setText} />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Message about this goal…" disabled={busy} />
        <Button variant="primary" disabled={busy || !text.trim()} aria-label="Send"><Send size={14} /></Button>
      </form>
    </Card>
  );
}

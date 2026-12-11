import { Moon } from "lucide-react";
import { useEffect, useState } from "react";
import { api, hm, mins } from "../api";
import { Button, Choice, Dialog, ErrorText, Textarea, cn } from "./ui";

// Guided end-of-day review: 1) what happened, 2) journals, 3) rate the day -> runs the nightly
// review now and shows tomorrow. How the day felt reshapes tomorrow (breaks, block length, focus target). Like Sunsama's "shutdown", but the plan comes from the solver.
interface Day {
  planned_min: number; done_min: number;
  done: { title: string; actual_min: number; difficulty: string }[];
  unfinished: { title: string; status: string }[];
  pauses: { title: string; reason: string }[];
  goals: { slug: string; title: string }[];
}

const TAGS: [string, string][] = [
  ["good_pace", "Good pace"], ["too_much", "Too much work"], ["stressed", "Stressful"], ["few_breaks", "Not enough breaks"],
  ["many_breaks", "Too many breaks"], ["blocks_too_long", "Blocks too long"], ["blocks_too_short", "Blocks too short"],
  ["too_little", "Could do more"],
];

export function ReviewDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [day, setDay] = useState<Day | null>(null);
  const [journals, setJournals] = useState<Record<string, { did_today: string; next_ideas: string }>>({});
  const [rating, setRating] = useState("3");
  const [energy, setEnergy] = useState("3");
  const [note, setNote] = useState("");
  const [helpful, setHelpful] = useState<"yes" | "somewhat" | "no" | null>(null);
  const [tags, setTags] = useState<string[]>([]);
  const [result, setResult] = useState<{
    tomorrow: { title: string; start_at: string }[]; subtasks: { title: string }[];
    learned?: { changes: string[]; reply: string; saved_about_you: string };
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setStep(0); setResult(null); setError(null);
    api<Day>("/review/day").then((d) => {
      setDay(d);
      setJournals(Object.fromEntries(d.goals.map((g) => [g.slug, { did_today: "", next_ideas: "" }])));
    }).catch((e) => setError(e.message));
  }, [open]);

  async function finish() {
    setBusy(true); setError(null);
    try {
      const r = await api<typeof result>("/review/shutdown", { json: {
        rating: Number(rating), energy: Number(energy), note, helpful, tags,
        journals: Object.entries(journals).map(([slug, j]) => ({ slug, ...j })),
      } });
      setResult(r); setStep(3); onDone();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  const scale = ["1", "2", "3", "4", "5"].map((v) => ({ value: v, label: v }));
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="End-of-day review" wide>
      <ol className="mb-4 flex gap-2 text-xs">
        {["Your day", "Journals", "Rate & plan", "Tomorrow"].map((s, i) => (
          <li key={s} className={i === step ? "rounded-aw bg-accent px-2 py-0.5 text-on-accent" : "px-2 py-0.5 text-muted"}>{i + 1}. {s}</li>
        ))}
      </ol>
      {step === 0 && day && (
        <div className="space-y-3 text-sm">
          <p><b>{mins(day.done_min)}</b> done of {mins(day.planned_min)} planned.</p>
          {day.done.length > 0 && <div><p className="font-medium">Done</p><ul className="list-disc pl-5">{day.done.map((x, i) => <li key={i}>{x.title} · {x.actual_min}m · {x.difficulty}</li>)}</ul></div>}
          {day.unfinished.length > 0 && <div><p className="font-medium">Not finished (the planner will move these)</p><ul className="list-disc pl-5 text-muted">{day.unfinished.map((x, i) => <li key={i}>{x.title} · {x.status}</li>)}</ul></div>}
          {day.pauses.length > 0 && <p className="text-muted">Pauses: {day.pauses.map((p) => p.reason.replace("_", " ")).join(", ")}</p>}
          <Button variant="primary" onClick={() => setStep(1)}>Next</Button>
        </div>
      )}
      {step === 1 && day && (
        <div className="space-y-4">
          {day.goals.length === 0 && <p className="text-sm text-muted">No habit goals yet.</p>}
          {day.goals.map((g) => (
            <div key={g.slug} className="space-y-1.5">
              <p className="text-sm font-medium">{g.title}</p>
              <Textarea placeholder="What I did today" value={journals[g.slug]?.did_today ?? ""} onChange={(e) => setJournals({ ...journals, [g.slug]: { ...journals[g.slug], did_today: e.target.value } })} />
              <Textarea placeholder="Thinking of adding next" value={journals[g.slug]?.next_ideas ?? ""} onChange={(e) => setJournals({ ...journals, [g.slug]: { ...journals[g.slug], next_ideas: e.target.value } })} />
            </div>
          ))}
          <div className="flex gap-2"><Button onClick={() => setStep(0)}>Back</Button><Button variant="primary" onClick={() => setStep(2)}>Next</Button></div>
        </div>
      )}
      {step === 2 && (
        <div className="space-y-3">
          <p className="text-sm">How did today feel?</p>
          <div className="flex gap-1.5">
            {["😣", "🙁", "😐", "🙂", "😄"].map((f, i) => (
              <button key={f} onClick={() => setRating(String(i + 1))} aria-label={`${i + 1} of 5`}
                className={cn("flex-1 rounded-aw border py-1.5 text-xl transition", rating === String(i + 1) ? "border-accent bg-accent/10 scale-105" : "border-line hover:bg-hover")}>{f}</button>
            ))}
          </div>
          <p className="text-sm">Did the plan help?</p>
          <div className="flex gap-1.5">
            {(["yes", "somewhat", "no"] as const).map((h) => (
              <button key={h} onClick={() => setHelpful(h)} className={cn("flex-1 rounded-aw border px-2 py-1.5 text-sm capitalize", helpful === h ? "border-accent bg-accent/10" : "border-line hover:bg-hover")}>{h}</button>
            ))}
          </div>
          <p className="text-sm">Anything about how it was shaped?</p>
          <div className="flex flex-wrap gap-1.5">
            {TAGS.map(([k, label]) => (
              <button key={k} onClick={() => setTags((t) => (t.includes(k) ? t.filter((x) => x !== k) : [...t, k]))}
                className={cn("rounded-full border px-2.5 py-1 text-xs", tags.includes(k) ? "border-accent bg-accent text-on-accent" : "border-line hover:bg-hover")}>{label}</button>
            ))}
          </div>
          <p className="text-sm">Energy?</p><Choice value={energy} options={scale} onChange={setEnergy} />
          <Textarea placeholder="In your own words: what made it hard or easy? Tempus reads this and adjusts." value={note} onChange={(e) => setNote(e.target.value)} />
          <ErrorText error={error} />
          <div className="flex gap-2">
            <Button onClick={() => setStep(1)}>Back</Button>
            <Button variant="primary" disabled={busy} onClick={finish}><Moon size={14} /> {busy ? "Planning tomorrow…" : "Shut down & plan tomorrow"}</Button>
          </div>
        </div>
      )}
      {step === 3 && result && (
        <div className="space-y-3 text-sm">
          <Recap />
          {result.learned && (
            <div className="space-y-1.5 rounded-aw bg-wash p-3">
              <p>{result.learned.reply}</p>
              {result.learned.changes.length > 0 && (
                <ul className="space-y-0.5">{result.learned.changes.map((c) => <li key={c} className="text-xs">↻ {c}</li>)}</ul>
              )}
              {result.learned.saved_about_you && <p className="text-xs text-muted">Saved to your profile: “{result.learned.saved_about_you}”</p>}
            </div>
          )}
          <p className="font-medium">Tomorrow</p>
          <ul className="space-y-1">{result.tomorrow.map((t, i) => <li key={i}><span className="text-muted">{hm(t.start_at)}</span> {t.title}</li>)}</ul>
          {result.subtasks.length > 0 && <p className="text-muted">New practice from your journals: {result.subtasks.map((s) => s.title).join(" · ")}</p>}
          <Button variant="primary" onClick={onClose}>Good night</Button>
        </div>
      )}
      {!day && <ErrorText error={error} />}
    </Dialog>
  );
}

// Tonight's recap: three numbers from the day itself, then what changes tomorrow (below).
function Recap() {
  const [r, setR] = useState<{ done_min: number; blocks_done: number; blocks_planned: number; earned_min: number } | null>(null);
  useEffect(() => { api<{ recap: typeof r }>("/day/plan").then((p) => setR(p.recap)).catch(() => undefined); }, []);
  if (!r) return null;
  const h = (m: number) => (m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}` : `${m}m`);
  return (
    <div className="rise grid grid-cols-3 gap-2 rounded-xl bg-gradient-to-br from-[color-mix(in_srgb,var(--color-a-health)_16%,transparent)] to-accent/10 p-3">
      {[[h(r.done_min), "focused"], [`${r.blocks_done}/${r.blocks_planned}`, "blocks as planned"], [`+${r.earned_min}`, "min earned"]].map(([v, l]) => (
        <div key={l}><p className="font-display text-2xl tabular-nums">{v}</p><p className="text-xs text-muted">{l}</p></div>
      ))}
    </div>
  );
}

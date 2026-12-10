import { Check, ExternalLink, FlaskConical, Search, ThumbsDown, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { PlayCard, Playbook, Reference } from "../api";
import { api } from "../api";
import { Button, ErrorText, cn } from "../components/ui";
import { openTaskPage } from "../lib/router";
import { STATUS } from "../lib/status";

// The playbook: techniques Tempus tries on you, one small experiment a day, each with its evidence and your
// own record. Tempus reads your day first (busy days only get light touches) and you always answer it.
export function PlaybookView({ version, onChanged }: { version: number; onChanged: () => void }) {
  const [pb, setPb] = useState<Playbook | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<Playbook>("/playbook").then(setPb).catch((e) => setError(e.message)); }, [version]);
  const call = async (path: string, json?: unknown, method?: string) => {
    setBusy(true); setError(null);
    try { setPb(await api<Playbook>(path, { json, method })); onChanged(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const research = async () => {
    setBusy(true); setNote(null);
    try {
      const r = await api<{ proposed?: string[]; skipped?: string }>("/playbook/research", { method: "POST" });
      setNote(r.skipped ?? (r.proposed?.length ? `Found: ${r.proposed.join(", ")}. Approve them below.` : "Nothing new this time."));
      setPb(await api<Playbook>("/playbook"));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  if (!pb) return <ErrorText error={error} />;
  const proposed = pb.cards.filter((c) => c.status === "proposed");
  const rest = pb.cards.filter((c) => c.status !== "proposed");
  const ladder = pb.cards.find((c) => c.levels.length);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex-1">
          <h1 className="text-3xl font-semibold tracking-tight">Playbook</h1>
          <p className="text-sm text-muted">Techniques backed by research, tried on you one small step a day. What works stays.</p>
        </div>
        <Button variant="ghost" disabled={busy} onClick={() => void research()}><Search size={14} /> Find new techniques</Button>
      </div>
      <ErrorText error={error} />
      {note && <p className="text-sm text-muted">{note}</p>}

      <section className="tile p-5" style={{ borderColor: "color-mix(in srgb, var(--color-accent) 40%, transparent)" }}>
        <p className="mb-1 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-accent"><FlaskConical size={13} /> Today's experiment</p>
        {pb.today ? (
          <>
            <button className="text-left text-lg font-medium enabled:hover:underline" disabled={!pb.today.task_id}
              onClick={() => pb.today?.task_id && openTaskPage(pb.today.task_id)}>{pb.today.label}</button>
            {pb.today.why.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-muted">{pb.today.why.map((w) => <li key={w}>{w}</li>)}</ul>}
            {pb.today.answer ? (
              <p className="mt-2 text-sm text-muted">{pb.today.answer === "ok" ? "You're in." : "Taken off today's plan."}</p>
            ) : (
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="primary" disabled={busy} onClick={() => void call("/playbook/today", { answer: "ok" })}><Check size={13} /> Sounds good</Button>
                <Button size="sm" variant="soft" disabled={busy} onClick={() => void call("/playbook/today", { answer: "not_today" })}>Not today</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => void call("/playbook/today", { answer: "not_for_me" })}><ThumbsDown size={13} /> Not for me</Button>
              </div>
            )}
          </>
        ) : <p className="text-sm text-muted">Nothing today: either the day is full, or nothing fits right now. Tempus checks again tomorrow morning.</p>}
      </section>

      {ladder && (
        <section className="tile p-5">
          <p className="mb-3 font-semibold">{ladder.name}</p>
          <ol className="grid gap-2 sm:grid-cols-5">
            {ladder.levels.map((l, i) => (
              <li key={l} className={cn("rounded-xl border p-3 text-sm", i + 1 < ladder.level ? "border-transparent" : "border-line")}
                style={i + 1 < ladder.level ? { background: "color-mix(in srgb, var(--color-s-done) 18%, var(--color-paper))" }
                  : i + 1 === ladder.level ? { borderColor: STATUS.progress.color } : undefined}>
                <span className="block text-[11px] text-muted">Step {i + 1}{i + 1 === ladder.level ? " · now" : i + 1 < ladder.level ? " · done" : ""}</span>
                {l}
              </li>
            ))}
          </ol>
          <p className="mt-2 text-xs text-muted">Three steps in a row moves you up; two skipped moves you back. On a hard day it's one step easier.</p>
        </section>
      )}

      {proposed.length > 0 && (
        <section className="space-y-3">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Found by research: approve what you'd like to try</p>
          <div className="grid gap-3 md:grid-cols-2">{proposed.map((c) => <Card key={c.key} c={c} busy={busy} call={call} />)}</div>
        </section>
      )}
      <section className="space-y-3">
        <p className="text-xs font-medium uppercase tracking-wide text-muted">Your techniques</p>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{rest.map((c) => <Card key={c.key} c={c} busy={busy} call={call} />)}</div>
      </section>

      <section className="tile p-5">
        <p className="mb-2 font-semibold">What Tempus researches</p>
        <p className="mb-3 text-sm text-muted">Each week: what you're struggling with and what you want first, then one of these fields in turn. Every find keeps its real source; you approve it before it's tried.</p>
        <div className="flex flex-wrap gap-2">{pb.fields.map((f) => <span key={f.key} className="rounded-full border border-line px-3 py-1 text-xs">{f.name}</span>)}</div>
      </section>

      <p className="text-xs text-muted">
        How Tempus picks: each technique's record on you gives a chance it works; it tries them in proportion to that
        chance, so what works comes up more and new ones still get tried. <Ref r={pb.method} />
      </p>

      {pb.recent.length > 0 && (
        <section className="tile p-5">
          <p className="mb-2 font-semibold">Recent experiments</p>
          <ul className="space-y-1.5 text-sm">
            {pb.recent.map((r) => (
              <li key={r.day} className="flex items-start gap-2">
                <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: r.outcome === "worked" ? STATUS.progress.color
                  : r.outcome === "did_not" ? STATUS.missed.color : "var(--color-line)" }} />
                <span className="w-24 shrink-0 text-muted">{new Date(r.day).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}</span>
                <span>{r.label}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** A study you can open: authors (year). Title. Venue. Read it. */
function Ref({ r }: { r: Reference }) {
  return (
    <span>
      {r.authors && <>{r.authors} </>}{r.year && <>({r.year}). </>}<em>{r.title}</em>{r.venue && <>. {r.venue}</>}.{" "}
      <a className="inline-flex items-center gap-0.5 text-accent hover:underline" href={r.url} target="_blank" rel="noreferrer">
        Read it <ExternalLink size={11} />
      </a>
    </span>
  );
}

function Card({ c, busy, call }: { c: PlayCard; busy: boolean; call: (path: string, json?: unknown, method?: string) => Promise<void> }) {
  const set = (status: string) => void call(`/playbook/${c.key}`, { status }, "PATCH");
  const tries = c.wins + c.losses;
  return (
    <div className={cn("tile flex flex-col gap-2 p-4", c.status === "off" && "opacity-60")}>
      <div className="flex items-start gap-2">
        <p className="flex-1 font-semibold">{c.name}</p>
        <span className="rounded-full bg-hover px-2 py-0.5 text-[11px] text-muted">{c.area}</span>
      </div>
      <p className="text-sm">{c.what}</p>
      <p className="text-sm text-muted">{c.why}</p>
      {c.references.length > 0 && (
        <div className="space-y-1.5 rounded-xl bg-hover/60 p-2.5">
          <p className="text-[11px] font-medium uppercase tracking-wide text-muted">The research</p>
          {c.references.map((r) => (
            <div key={r.url} className="text-xs">
              <Ref r={r} />
              {r.finding && <p className="text-muted">{r.finding}</p>}
            </div>
          ))}
        </div>
      )}
      <div className="space-y-1">
        <div className="flex items-center gap-2 text-xs">
          <span className="text-muted">Tempus's estimate it works for you</span>
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-hover">
            <div className="h-full rounded-full" style={{ width: `${c.estimate * 100}%`, background: STATUS.progress.color }} />
          </div>
          <span className="tabular-nums">{Math.round(c.estimate * 100)}%</span>
        </div>
        <ul className="list-disc pl-5 text-xs text-muted">{c.fit.map((f) => <li key={f}>{f}</li>)}</ul>
        {tries > 0 && <p className="text-[11px] text-muted">worked {c.wins} of {tries}</p>}
      </div>
      <div className="mt-auto flex gap-2 pt-1">
        {c.status === "proposed" ? (
          <>
            <Button size="sm" variant="primary" disabled={busy} onClick={() => set("active")}><Check size={13} /> Try it</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => set("declined")}><X size={13} /> No thanks</Button>
          </>
        ) : (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => set(c.status === "off" ? "active" : "off")}>
            {c.status === "off" ? "Turn on" : "Turn off"}
          </Button>
        )}
      </div>
    </div>
  );
}

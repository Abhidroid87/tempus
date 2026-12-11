import { AlertTriangle, CheckCircle2, Clock, History, Play, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, Task } from "../api";
import { api, hm, mins } from "../api";
import { Cover } from "../components/Cover";
import { Button, Card, ErrorText, cn } from "../components/ui";
import { AREA_LABEL, areaColor, areaOf } from "../lib/areas";
import { go, openGoalPage, openTaskPage } from "../lib/router";

interface Tile extends Task { steps_done: number; steps: number; next_block: Block | null; flag: string | null; completed_at?: string | null }
export interface GoalTile {
  slug: string; title: string; why: string; area: string; status: string; next_slot: string | null; lessons: number; odds: number;
  slot: { start: string; minutes: number; days_text: string } | null;
}
type Board = Record<"now" | "next" | "later" | "waiting" | "done", Tile[]> & { goals: GoalTile[] };
interface Hist { tasks: (Tile & { outcome?: { estimate_min: number; actual_min: number; sessions: number } | null })[]; memories: { text: string; area: string }[] }

const LANES: { key: keyof Board; title: string; hint: string }[] = [
  { key: "now", title: "Now", hint: "running or scheduled today" },
  { key: "next", title: "Next", hint: "scheduled later" },
  { key: "later", title: "Later", hint: "no slot yet" },
  { key: "waiting", title: "Waiting", hint: "something blocks it" },
  { key: "done", title: "Done this week", hint: "" },
];

// Every task as a tile: what it is, how far along, when it's next, one flag at most. Click = its page.
export function TasksView({ version, onChanged }: { version: number; onChanged: () => void }) {
  const [board, setBoard] = useState<Board | null>(null);
  const [tab, setTab] = useState<"board" | "history">("board");
  const [hist, setHist] = useState<Hist | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Board>("/tasks/board").then(setBoard).catch((e) => setError(e.message)); }, [version]);
  useEffect(() => { if (tab === "history") api<Hist>("/tasks/history").then(setHist).catch((e) => setError(e.message)); }, [tab, version]);
  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl">Tasks</h1>
          <p className="text-sm text-muted">Everything on your plate, by where it stands. Open one to see its plan, notes and chat.</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-xl bg-wash p-1">
            {(["board", "history"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)}
                className={cn("rounded-lg px-3 py-1.5 text-sm transition", tab === t ? "bg-paper font-medium shadow-sm" : "text-muted hover:text-ink")}>
                {t === "board" ? "Board" : "History"}
              </button>
            ))}
          </div>
          <Button variant="primary" onClick={() => go("chat")}><Plus size={15} /> New</Button>
        </div>
      </header>
      <ErrorText error={error} />
      {tab === "board" && board && board.goals.length > 0 && (
        <section className="space-y-3">
          <h2 className="flex items-baseline gap-2 text-sm font-semibold uppercase tracking-wide text-muted">
            Long-term goals <span className="rounded-full bg-wash px-2 py-0.5 text-xs font-medium normal-case">{board.goals.length}</span>
            <span className="text-xs font-normal normal-case">· recurring slots</span>
          </h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">{board.goals.map((g) => <GoalCard key={g.slug} g={g} />)}</div>
        </section>
      )}
      {tab === "board" && board && LANES.map(({ key, title, hint }) => board[key].length > 0 && (
        <section key={key} className="space-y-3">
          <h2 className="flex items-baseline gap-2 text-sm font-semibold uppercase tracking-wide text-muted">
            {title} <span className="rounded-full bg-wash px-2 py-0.5 text-xs font-medium normal-case">{board[key].length}</span>
            {hint && <span className="text-xs font-normal normal-case">· {hint}</span>}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {(board[key] as Tile[]).map((t) => <TaskTile key={t.id} t={t} onChanged={onChanged} />)}
          </div>
        </section>
      ))}
      {tab === "board" && board && Object.values(board).every((l) => (l as unknown[]).length === 0) && (
        <Card className="p-8 text-center">
          <p className="font-display text-xl">Nothing here yet</p>
          <p className="mt-1 text-sm text-muted">Tell Tempus what you want to do; it drafts the task with you.</p>
          <Button variant="primary" className="mt-4" onClick={() => go("chat")}>Start in Chat</Button>
        </Card>
      )}
      {tab === "history" && hist && <HistoryList hist={hist} />}
    </div>
  );
}

function TaskTile({ t, onChanged }: { t: Tile; onChanged: () => void }) {
  const pct = t.steps ? (t.steps_done / t.steps) * 100 : t.estimate_min ? ((t.estimate_min - t.remaining_min) / t.estimate_min) * 100 : 0;
  const c = areaColor(t.area);
  const done = t.status === "done";
  return (
    <Card interactive onClick={() => openTaskPage(t.id)} className="group flex flex-col gap-3 overflow-hidden p-0"
      style={{ background: `color-mix(in srgb, ${c} 5%, var(--color-paper))` }}>
      <Cover title={t.title} area={t.area} className="h-14 rounded-none" />
      <div className="flex flex-1 flex-col gap-2.5 px-4 pb-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="rounded-full px-2 py-0.5 text-[11px] font-medium" style={{ background: `color-mix(in srgb, ${c} 15%, transparent)`, color: c }}>
            {AREA_LABEL[areaOf(t.area)]}
          </span>
          {t.cognitive_demand === "fresh_mind" && <span className="rounded-full bg-wash px-2 py-0.5 text-[11px] text-muted">fresh mind</span>}
          {t.deadline && <span className="ml-auto flex items-center gap-1 text-[11px] text-muted"><Clock size={11} />
            due {new Date(t.deadline).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}</span>}
        </div>
        <p className={cn("line-clamp-2 font-medium leading-snug", done && "text-muted line-through")}>{t.title}</p>
        <div className="space-y-1">
          <div className="h-1.5 overflow-hidden rounded-full bg-line/70"><div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: c }} /></div>
          <p className="text-xs text-muted tabular-nums">
            {t.steps ? `${t.steps_done}/${t.steps} steps · ` : ""}{mins(t.estimate_min - t.remaining_min)} of ~{mins(t.estimate_min)}
          </p>
        </div>
        <div className="mt-auto flex items-center justify-between gap-2">
          {done ? <span className="flex items-center gap-1 text-xs text-muted"><CheckCircle2 size={13} /> done</span>
            : t.next_block ? <span className="text-xs text-muted">▶ {new Date(t.next_block.start_at).toLocaleDateString([], { weekday: "short" })} {hm(t.next_block.start_at)}</span>
            : <span className="text-xs text-muted">No slot yet</span>}
          {t.flag && <span className="flex items-center gap-1 rounded-full bg-tier1/10 px-2 py-0.5 text-[11px] text-tier1"><AlertTriangle size={11} />{t.flag}</span>}
          {t.next_block?.status === "planned" && !t.flag && (
            <Button size="sm" variant="soft" className="opacity-0 transition group-hover:opacity-100"
              onClick={(e) => { e.stopPropagation(); void api(`/blocks/${t.next_block!.id}/start`, { method: "POST" }).then(onChanged); }}>
              <Play size={12} /> Start
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

function HistoryList({ hist }: { hist: Hist }) {
  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
      <Card className="divide-y divide-line p-0">
        {hist.tasks.length === 0 && <p className="p-6 text-sm text-muted">Finished tasks will show up here.</p>}
        {hist.tasks.map((t) => (
          <button key={t.id} onClick={() => openTaskPage(t.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-hover">
            <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: areaColor(t.area) }} />
            <span className={cn("flex-1 truncate", t.status === "dropped" && "text-muted line-through")}>{t.title}</span>
            {t.outcome && <span className="text-xs text-muted tabular-nums">{t.outcome.actual_min}/{t.outcome.estimate_min} min · compacted</span>}
            <span className="text-xs text-muted">{t.completed_at ? new Date(t.completed_at).toLocaleDateString([], { day: "numeric", month: "short" }) : ""}</span>
          </button>
        ))}
      </Card>
      <Card className="space-y-2">
        <p className="flex items-center gap-1.5 text-sm font-medium"><History size={14} /> What Tempus kept from older work</p>
        <p className="text-xs text-muted">After 3 months a finished task keeps only its outcome; after 6 months it's removed and this lesson is what remains.</p>
        {hist.memories.length === 0 && <p className="text-xs text-muted">Nothing yet.</p>}
        {hist.memories.map((m, i) => <p key={i} className="text-sm"><span className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: areaColor(m.area) }} />{m.text}</p>)}
      </Card>
    </div>
  );
}

export function GoalCard({ g }: { g: GoalTile }) {
  const c = areaColor(g.area);
  return (
    <Card interactive onClick={() => openGoalPage(g.slug)} className="flex flex-col gap-2 overflow-hidden p-0"
      style={{ background: `color-mix(in srgb, ${c} 6%, var(--color-paper))` }}>
      <Cover title={g.title} area={g.area} className="h-14 rounded-none" />
      <div className="flex flex-1 flex-col gap-1.5 px-4 pb-4">
        <div className="flex items-center gap-1.5">
          <span className="rounded-full bg-goal/15 px-2 py-0.5 text-[11px] font-medium text-goal">Goal</span>
          {g.status === "paused" && <span className="rounded-full bg-wash px-2 py-0.5 text-[11px] text-muted">paused</span>}
          <span className="ml-auto text-[11px] text-muted">on track {Math.round(g.odds * 100)}%</span>
        </div>
        <p className="font-medium leading-snug">{g.title}</p>
        <p className="text-xs text-muted">{g.slot ? `${g.slot.days_text} · ${g.slot.start} · ${g.slot.minutes} min` : "No slot yet"}</p>
        <p className="mt-auto text-xs text-muted">{g.next_slot ? `▶ next ${g.next_slot}` : ""}{g.lessons ? ` · ${g.lessons} lesson${g.lessons > 1 ? "s" : ""}` : ""}</p>
      </div>
    </Card>
  );
}

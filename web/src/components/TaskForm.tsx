import { AlertTriangle, CheckCircle2, Info, OctagonX, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import type { Block, GoalSummary, Task, TaskDetail, Verification as V } from "../api";
import { DayRibbon } from "./DayRibbon";
import { api, hm } from "../api";
import { Button, Choice, Dialog, ErrorText, Input, Label, Select, Textarea } from "./ui";

// Manual entry: you fill the form, the PC model verifies (dry-run solver + checks + goal fit),
// you see the impact (and ghost blocks on the ribbon), and only then can you lock it in.
interface Props {
  open: boolean; taskId: number | null; goals: GoalSummary[]; blocks: Block[]; tiers: Record<number, number>;
  onClose: () => void; onLocked: () => void; onGhost: (g: V["ghost"] | null) => void;
}

const toLocal = (iso: string | null) => (iso ? new Date(new Date(iso).getTime() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "");
const fromLocal = (v: string) => (v ? new Date(v).toISOString() : null);

const empty = { title: "", estimate_min: 30, tier: 2 as 1 | 2 | 3, deadline: "", cognitive_demand: "free_time" as Task["cognitive_demand"],
  time_windows: "any", goal_slug: "", why: "" };

export function TaskForm({ open, taskId, goals, blocks, tiers, onClose, onLocked, onGhost }: Props) {
  const [f, setF] = useState(empty);
  const [verification, setVerification] = useState<V | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setVerification(null); setError(null); onGhost(null);
    if (!taskId) { setF(empty); return; }
    api<TaskDetail>(`/tasks/${taskId}/detail`).then((t) => setF({
      title: t.title, estimate_min: t.estimate_min, tier: t.tier, deadline: toLocal(t.deadline),
      cognitive_demand: t.cognitive_demand, time_windows: t.time_windows_text, goal_slug: t.goal?.slug ?? "", why: t.why,
    })).catch((e) => setError(e.message));
  }, [open, taskId]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = <K extends keyof typeof empty>(k: K, v: (typeof empty)[K]) => {
    setF((x) => ({ ...x, [k]: v }));
    setVerification(null); // any change needs a fresh check
    onGhost(null);
  };

  const payload = () => ({
    title: f.title.trim(), estimate_min: Number(f.estimate_min), tier: f.tier, deadline: fromLocal(f.deadline),
    cognitive_demand: f.cognitive_demand, time_windows: f.time_windows.trim() || "any",
    goal_slug: f.goal_slug || null, why: f.why,
  });

  async function verify() {
    setBusy(true); setError(null);
    try {
      const p = payload();
      const body = taskId
        ? { task_id: taskId, patch: { ...p, remaining_min: undefined } }
        : { draft: p };
      const v = await api<V>("/verify/task", { json: body });
      setVerification(v);
      onGhost(v.ghost);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function lock() {
    setBusy(true); setError(null);
    try {
      if (taskId) await api(`/tasks/${taskId}`, { method: "PATCH", json: payload() });
      else await api("/tasks", { json: payload() });
      onGhost(null);
      onLocked();
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) { onGhost(null); onClose(); } }} title={taskId ? "Edit task" : "Add a task"} wide>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="md:col-span-2"><Label text="Title"><Input autoFocus value={f.title} onChange={(e) => set("title", e.target.value)} /></Label></div>
        <Label text="Estimate (minutes of focused work)"><Input type="number" min={5} step={5} value={f.estimate_min} onChange={(e) => set("estimate_min", Number(e.target.value))} /></Label>
        <Label text="Deadline" hint="Tier 1 = a hard deadline with real consequences">
          <Input type="datetime-local" value={f.deadline} onChange={(e) => set("deadline", e.target.value)} />
        </Label>
        <Label text="Tier">
          <Choice value={String(f.tier) as "1" | "2" | "3"} onChange={(v) => set("tier", Number(v) as 1 | 2 | 3)}
            options={[{ value: "1", label: "1 · Locked" }, { value: "2", label: "2 · Flexible" }, { value: "3", label: "3 · Displaceable" }]} />
        </Label>
        <Label text="Cognitive demand">
          <Choice value={f.cognitive_demand} onChange={(v) => set("cognitive_demand", v)}
            options={[{ value: "fresh_mind", label: "Fresh mind" }, { value: "free_time", label: "Free time" }]} />
        </Label>
        <Label text="When can you work on it?" hint="e.g. Mon-Fri 18:00-21:00; Sat 10-13  ·  'any' = whenever free">
          <Input value={f.time_windows} onChange={(e) => set("time_windows", e.target.value)} />
        </Label>
        <Label text="Long-term goal">
          <Select value={f.goal_slug} onChange={(e) => set("goal_slug", e.target.value)}>
            <option value="">— none —</option>
            {goals.map((g) => <option key={g.slug} value={g.slug}>{g.title}</option>)}
          </Select>
        </Label>
        <div className="md:col-span-2"><Label text="Why it matters (shown on the focus card)"><Textarea value={f.why} onChange={(e) => set("why", e.target.value)} /></Label></div>
      </div>

      {verification && <VerificationPanel v={verification} preview={{ blocks, tiers }} />}
      <ErrorText error={error} />

      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={verify} disabled={busy || !f.title.trim()}>
          <ShieldCheck size={14} /> {busy && !verification ? "Checking…" : "Check with PC model"}
        </Button>
        <Button variant="primary" onClick={lock} disabled={busy || !verification?.lockable}
          title={verification ? undefined : "Run the check first"}>
          Lock in
        </Button>
      </div>
    </Dialog>
  );
}

const ICON = { block: OctagonX, warn: AlertTriangle, info: Info, ok: CheckCircle2 };
const TONE = { block: "text-tier1", warn: "text-goal", info: "text-muted", ok: "text-green-600" };

export function VerificationPanel({ v, preview }: { v: V; preview?: { blocks: Block[]; tiers: Record<number, number> } }) {
  return (
    <div className="mt-4 space-y-2 rounded-lg border border-line bg-wash p-3">
      <p className="text-sm font-medium">
        {v.lockable ? "Verified" : "Can't lock yet"}
        {v.starts_at && <span className="font-normal text-muted"> · first block {new Date(v.starts_at).toLocaleDateString([], { weekday: "short" })} {hm(v.starts_at)}</span>}
      </p>
      <ul className="space-y-1">
        {v.checks.map((c, i) => {
          const Icon = ICON[c.level];
          return (
            <li key={i} className="flex gap-2 text-sm">
              <Icon size={15} className={`mt-0.5 shrink-0 ${TONE[c.level]}`} /> <span>{c.message}</span>
            </li>
          );
        })}
      </ul>
      {v.impact.moved.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">Domino detail</summary>
          <ul className="mt-1 space-y-0.5">{v.impact.moved.map((m, i) => <li key={i}>{m.title}: {m.shift_min > 0 ? "+" : ""}{m.shift_min} min</li>)}</ul>
        </details>
      )}
      {preview ? (
        <div className="rounded-md border border-line bg-paper p-1">
          <DayRibbon blocks={preview.blocks} tiers={preview.tiers} activity={null} ghost={v.ghost} />
        </div>
      ) : (
        <p className="text-[11px] text-muted">Use “Preview on timeline” to see the dashed plan on the main ribbon.</p>
      )}
    </div>
  );
}

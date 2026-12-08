import { Cover } from "../components/Cover";
import { MoneyChat } from "../components/MoneyChat";
import { openGoalPage } from "../lib/router";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type uPlot from "uplot";
import type { Check, GoalSummary } from "../api";
import { api, pct } from "../api";
import { AppBars } from "../components/AppBars";
import { Chart, axis, css } from "../components/Chart";
import { Button, Card, Choice, ErrorText, Input, Label, Select, cn } from "../components/ui";

const money = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString(undefined, { style: "currency", currency: "INR", maximumFractionDigits: 0 });

interface Trend { slug: string; title: string; points: { week_end: string; p_hit: number; lo: number; hi: number; n: number }[] }
interface Summary {
  month: string; income: number; spend: number; net: number; savings_rate: number | null; to_goals: number;
  by_category: Record<string, number>; by_necessity: Record<string, number>;
  transactions: { id: number; occurred_on: string; amount: number; direction: string; category: string; necessity: string; note: string; goal_id: number | null }[];
}
interface FinGoal {
  slug: string; title: string; target: number; saved: number; remaining: number; months_left: number; target_date: string;
  enough_data: boolean; reason?: string; p_hit: number | null; p_hit_with_cut: number | null; cut: number;
  waste_monthly_avg: number; monthly_net_mean: number | null; assumption: string;
  fan: { month: number; p10: number; p50: number; p90: number }[]; fan_with_cut: FinGoal["fan"];
}

export function GoalsFinanceView({ goals, version, onChanged }: { goals: GoalSummary[]; version: number; onChanged: () => void }) {
  const [trend, setTrend] = useState<Trend[]>([]);
  const [month, setMonth] = useState(() => new Date().toLocaleDateString("en-CA").slice(0, 7));
  const [sum, setSum] = useState<Summary | null>(null);
  const [fin, setFin] = useState<FinGoal[]>([]);
  const [cut, setCut] = useState<number | null>(null);

  useEffect(() => { api<Trend[]>("/analytics/odds-trend?weeks=8").then(setTrend); }, [version]);
  useEffect(() => { api<Summary>(`/finance/summary?month=${month}`).then(setSum); }, [month, version]);
  useEffect(() => {
    api<FinGoal[]>(`/finance/goals?cut=${cut ?? 0}`).then((g) => {
      setFin(g);
      if (cut === null && g[0]) setCut(Math.round(g[0].waste_monthly_avg)); // default: cut what you marked as waste
    });
  }, [cut, version]);

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-2xl">Goals & finance</h2>
        <p className="text-sm text-muted">Habit odds come from your anchor track record; money odds from a Monte Carlo of your own monthly savings.</p>
      </header>

      <section className="grid gap-4 lg:grid-cols-2">
        {goals.filter((g) => g.kind === "habit").map((g) => (
          <Card key={g.slug} className="overflow-hidden" interactive onClick={() => openGoalPage(g.slug)}>
            <Cover title={g.title} area={g.area} className="-mx-4 -mt-4 mb-3 h-24 rounded-none" />
            <div className="flex items-baseline justify-between">
              <h3>{g.title}</h3>
              <span className="text-sm">P(hit) <b>{pct(g.odds.p_hit_target)}</b></span>
            </div>
            <p className="mb-2 text-xs text-muted">{g.odds.done} done / {g.odds.missed} missed · rate {pct(g.odds.mean)} [{pct(g.odds.ci90[0])}–{pct(g.odds.ci90[1])}] · n={g.odds.n}</p>
            <OddsTrend t={trend.find((x) => x.slug === g.slug)} />
          </Card>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_420px]">
        <div className="space-y-2">
          <h3 className="text-lg">Your money, in a conversation</h3>
          <p className="text-sm text-muted">Say what's happening (eating out a lot, a bill coming, something you want to buy). Tempus asks what it
            needs, shows what a change does to your savings goals, and logs things only when you press Apply.</p>
        </div>
        <MoneyChat onChanged={onChanged} />
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <h3 className="text-lg">Money this month</h3>
          <Input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="w-44" />
        </div>
        {sum && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {[["Income", money(sum.income)], ["Spending", money(sum.spend)], ["Net", money(sum.net)],
              ["Savings rate", sum.savings_rate == null ? "—" : pct(sum.savings_rate)], ["Waste", money(sum.by_necessity.waste)]].map(([k, v]) => (
              <Card key={k} className="p-3"><p className="text-xs text-muted">{k}</p><p className={cn("font-display text-xl", k === "Waste" && "text-tier1")}>{v}</p></Card>
            ))}
          </div>
        )}
        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <h4 className="mb-2 text-sm">Where it went</h4>
            <AppBars items={Object.entries(sum?.by_category ?? {}).map(([name, v]) => ({ name, minutes: v, hint: `${name}: ${money(v)}` }))} empty="No spending logged this month" format={money} />
            <p className="mt-2 text-[11px] text-muted">Bar = share of the biggest category.</p>
          </Card>
          <Card className="lg:col-span-2">
            <AddTransaction goals={fin} onSaved={onChanged} />
            <Transactions sum={sum} onChanged={onChanged} />
          </Card>
        </div>
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h3 className="text-lg">Finance goals</h3>
          {fin.length > 0 && (
            <label className="flex items-center gap-2 text-sm">What if I cut
              <input type="range" min={0} max={Math.max(20000, (fin[0]?.waste_monthly_avg ?? 0) * 3)} step={500} value={cut ?? 0} onChange={(e) => setCut(Number(e.target.value))} />
              <b className="w-24 tabular-nums">{money(cut ?? 0)}</b>/month
            </label>
          )}
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          {fin.map((g) => <FinanceGoalCard key={g.slug} g={g} />)}
          <NewFinanceGoal onSaved={onChanged} />
        </div>
      </section>
    </div>
  );
}

function OddsTrend({ t }: { t?: Trend }) {
  const data = useMemo<uPlot.AlignedData | null>(() => !t ? null : [
    t.points.map((p) => new Date(`${p.week_end}T12:00`).getTime() / 1000),
    t.points.map((p) => p.hi), t.points.map((p) => p.p_hit), t.points.map((p) => p.lo),
  ], [t]);
  const opts = useMemo<Omit<uPlot.Options, "width" | "height">>(() => ({
    legend: { show: false }, cursor: { y: false },
    scales: { y: { range: [0, 1] } },
    axes: [axis(), { ...axis(), values: (_u, v) => v.map((x) => `${Math.round(x * 100)}%`) }],
    series: [{}, { stroke: "transparent" }, { stroke: css("--color-accent"), width: 2, label: "P(hit)" }, { stroke: "transparent" }],
    bands: [{ series: [1, 3], fill: "rgba(10,120,255,0.12)" }],
  }), []);
  if (!data || !t?.points.some((p) => p.n > 0)) return <p className="py-6 text-center text-xs text-muted">The trend appears once goal slots have been done or missed.</p>;
  return <Chart data={data} opts={opts} height={140} />;
}

function FinanceGoalCard({ g }: { g: FinGoal }) {
  const data = useMemo<uPlot.AlignedData>(() => {
    const now = Date.now() / 1000;
    const xs = [now, ...g.fan.map((f) => now + f.month * 30.4 * 86400)];
    const start = [g.saved];
    return [xs, start.concat(g.fan.map((f) => f.p90)), start.concat(g.fan.map((f) => f.p50)), start.concat(g.fan.map((f) => f.p10)),
      start.concat(g.fan_with_cut.map((f) => f.p50)), xs.map(() => g.target)];
  }, [g]);
  const opts = useMemo<Omit<uPlot.Options, "width" | "height">>(() => ({
    legend: { show: true }, cursor: { y: false },
    axes: [axis(), { ...axis(), size: 70, values: (_u, v) => v.map((x) => `₹${Math.round(x / 1000)}k`) }],
    series: [{}, { label: "90th", stroke: "transparent" }, { label: "Median", stroke: css("--color-accent"), width: 2 }, { label: "10th", stroke: "transparent" },
      { label: "With cut", stroke: "#2e9d57", width: 2, dash: [5, 4] }, { label: "Target", stroke: css("--color-tier1"), width: 1, dash: [2, 3] }],
    bands: [{ series: [1, 3], fill: "rgba(10,120,255,0.12)" }],
  }), []);
  return (
    <Card>
      <div className="flex items-baseline justify-between gap-2">
        <h4>{g.title}</h4>
        <span className="text-sm">{money(g.saved)} / {money(g.target)} by {new Date(g.target_date).toLocaleDateString([], { month: "short", year: "numeric" })}</span>
      </div>
      {g.enough_data ? (
        <>
          <p className="mt-1 text-sm">P(hit) <b>{pct(g.p_hit ?? 0)}</b>
            {g.cut > 0 && <> → <b className="text-[#2e9d57]">{pct(g.p_hit_with_cut ?? 0)}</b> if you cut {money(g.cut)}/month</>}</p>
          <p className="mb-2 text-[11px] text-muted">Avg net {money(g.monthly_net_mean)}/month · {g.months_left} months left · assumes {g.assumption}</p>
          {g.fan.length > 0 && <Chart data={data} opts={opts} height={180} />}
        </>
      ) : <p className="mt-2 text-sm text-muted">No odds yet: {g.reason}. Log income and spending for a couple of months; no guesses until then.</p>}
    </Card>
  );
}

function NewFinanceGoal({ onSaved }: { onSaved: () => void }) {
  const [f, setF] = useState({ title: "", target_amount: "", target_date: "", saved_amount: "0" });
  const [error, setError] = useState<string | null>(null);
  return (
    <Card className="border-dashed">
      <h4 className="mb-2 text-sm">New finance goal</h4>
      <div className="grid gap-2 sm:grid-cols-2">
        <Label text="Name"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Emergency fund" /></Label>
        <Label text="Target (₹)"><Input type="number" value={f.target_amount} onChange={(e) => setF({ ...f, target_amount: e.target.value })} /></Label>
        <Label text="By"><Input type="date" value={f.target_date} onChange={(e) => setF({ ...f, target_date: e.target.value })} /></Label>
        <Label text="Already saved (₹)"><Input type="number" value={f.saved_amount} onChange={(e) => setF({ ...f, saved_amount: e.target.value })} /></Label>
      </div>
      <ErrorText error={error} />
      <Button className="mt-2" disabled={!f.title || !f.target_amount || !f.target_date}
        onClick={() => api("/finance/goals", { json: { slug: f.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""), title: f.title,
          target_amount: Number(f.target_amount), target_date: f.target_date, saved_amount: Number(f.saved_amount || 0) } })
          .then(() => { setF({ title: "", target_amount: "", target_date: "", saved_amount: "0" }); onSaved(); }).catch((e) => setError(e.message))}>
        <Plus size={14} /> Add goal
      </Button>
    </Card>
  );
}

function AddTransaction({ goals, onSaved }: { goals: FinGoal[]; onSaved: () => void }) {
  const blank = { occurred_on: new Date().toLocaleDateString("en-CA"), amount: "", direction: "expense", category: "", necessity: "useful", note: "", goal_slug: "" };
  const [f, setF] = useState(blank);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const body = () => ({ ...f, amount: Number(f.amount), category: f.category || "other", goal_slug: f.goal_slug || null });
  const set = (k: keyof typeof blank, v: string) => { setF({ ...f, [k]: v }); setChecks(null); };
  return (
    <div className="mb-3 space-y-2">
      <h4 className="text-sm">Log money</h4>
      <div className="grid gap-2 sm:grid-cols-6">
        <Input type="date" value={f.occurred_on} onChange={(e) => set("occurred_on", e.target.value)} className="sm:col-span-2" />
        <Input type="number" placeholder="Amount ₹" value={f.amount} onChange={(e) => set("amount", e.target.value)} />
        <Input placeholder="Category" value={f.category} onChange={(e) => set("category", e.target.value)} />
        <Select value={f.goal_slug} onChange={(e) => set("goal_slug", e.target.value)} className="sm:col-span-2">
          <option value="">Not towards a goal</option>{goals.map((g) => <option key={g.slug} value={g.slug}>→ {g.title}</option>)}
        </Select>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Choice value={f.direction} onChange={(v) => set("direction", v)} options={[{ value: "expense", label: "Expense" }, { value: "income", label: "Income" }]} />
        {f.direction === "expense" && <Choice value={f.necessity} onChange={(v) => set("necessity", v)} options={[{ value: "essential", label: "Essential" }, { value: "useful", label: "Useful" }, { value: "waste", label: "Waste" }]} />}
        <Input placeholder="Note" value={f.note} onChange={(e) => set("note", e.target.value)} className="min-w-40 flex-1" />
      </div>
      {checks && (
        <ul className="space-y-0.5 rounded-aw bg-wash p-2 text-sm">{checks.map((c, i) => <li key={i} className={c.level === "warn" ? "text-goal" : "text-muted"}>• {c.message}</li>)}</ul>
      )}
      <ErrorText error={error} />
      <div className="flex gap-2">
        <Button disabled={!f.amount} onClick={() => api<{ checks: Check[] }>("/verify/transaction", { json: body() }).then((r) => setChecks(r.checks)).catch((e) => setError(e.message))}>Check impact</Button>
        <Button variant="primary" disabled={!checks} onClick={() => api("/finance/transactions", { json: body() }).then(() => { setF(blank); setChecks(null); onSaved(); }).catch((e) => setError(e.message))}>Save</Button>
      </div>
    </div>
  );
}

function Transactions({ sum, onChanged }: { sum: Summary | null; onChanged: () => void }) {
  if (!sum?.transactions.length) return <p className="text-sm text-muted">No transactions this month.</p>;
  return (
    <div className="max-h-72 overflow-y-auto">
      <table className="w-full text-sm">
        <tbody>
          {sum.transactions.map((t) => (
            <tr key={t.id} className="border-t border-line">
              <td className="py-1.5 text-muted">{t.occurred_on.slice(5)}</td>
              <td className="py-1.5">{t.category}{t.note && <span className="text-muted"> · {t.note}</span>}</td>
              <td className="py-1.5"><span className="rounded-aw px-1.5 py-0.5 text-[11px]" style={{ background: t.goal_id ? "#B0BEC5" : t.direction === "income" ? "#A5D6A7" : t.necessity === "waste" ? "#EF9A9A" : "#E3F2FD", color: "rgb(40 44 60)" }}>
                {t.goal_id ? "to goal" : t.direction === "income" ? "income" : t.necessity}</span></td>
              <td className={cn("py-1.5 text-right tabular-nums", t.direction === "income" && "text-[#2e9d57]")}>{t.direction === "income" ? "+" : "−"}{money(t.amount)}</td>
              <td className="py-1.5 text-right"><button aria-label="Delete" onClick={() => api(`/finance/transactions/${t.id}`, { method: "DELETE" }).then(onChanged)} className="text-muted hover:text-tier1"><Trash2 size={14} /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

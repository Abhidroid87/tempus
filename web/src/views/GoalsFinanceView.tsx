import { ArrowUpRight, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type uPlot from "uplot";
import type { Check, GoalSummary } from "../api";
import { api, pct } from "../api";
import { AppBars } from "../components/AppBars";
import { Chart, axis, css } from "../components/Chart";
import { Cover } from "../components/Cover";
import { MoneyChat } from "../components/MoneyChat";
import { Button, Card, Choice, ErrorText, Input, Label, Select, cn } from "../components/ui";
import { openGoalPage } from "../lib/router";

const money = (n: number | null | undefined) =>
  n == null ? "—" : n.toLocaleString(undefined, { style: "currency", currency: "INR", maximumFractionDigits: 0 });

interface Trend {
  slug: string;
  title: string;
  points: { week_end: string; p_hit: number; lo: number; hi: number; n: number }[];
}

interface Summary {
  month: string;
  income: number;
  spend: number;
  net: number;
  savings_rate: number | null;
  to_goals: number;
  by_category: Record<string, number>;
  by_necessity: Record<string, number>;
  transactions: {
    id: number;
    occurred_on: string;
    amount: number;
    direction: string;
    category: string;
    necessity: string;
    note: string;
    goal_id: number | null;
  }[];
}

interface FinGoal {
  slug: string;
  title: string;
  target: number;
  saved: number;
  remaining: number;
  months_left: number;
  target_date: string;
  enough_data: boolean;
  reason?: string;
  p_hit: number | null;
  p_hit_with_cut: number | null;
  cut: number;
  waste_monthly_avg: number;
  monthly_net_mean: number | null;
  assumption: string;
  fan: { month: number; p10: number; p50: number; p90: number }[];
  fan_with_cut: FinGoal["fan"];
}

export function GoalsFinanceView({
  goals, version, onChanged,
}: {
  goals: GoalSummary[];
  version: number;
  onChanged: () => void;
}) {
  const [trend, setTrend] = useState<Trend[]>([]);
  const [month, setMonth] = useState(() => new Date().toLocaleDateString("en-CA").slice(0, 7));
  const [sum, setSum] = useState<Summary | null>(null);
  const [fin, setFin] = useState<FinGoal[]>([]);
  const [cut, setCut] = useState<number | null>(null);

  useEffect(() => { api<Trend[]>("/analytics/odds-trend?weeks=8").then(setTrend).catch(() => undefined); }, [version]);
  useEffect(() => { api<Summary>(`/finance/summary?month=${month}`).then(setSum).catch(() => undefined); }, [month, version]);
  useEffect(() => {
    api<FinGoal[]>(`/finance/goals?cut=${cut ?? 0}`).then((g) => {
      setFin(g);
      if (cut === null && g[0]) setCut(Math.round(g[0].waste_monthly_avg));
    }).catch(() => undefined);
  }, [cut, version]);

  const habitGoals = goals.filter((g) => g.kind === "habit");

  return (
    <div className="space-y-8">
      <header>
        <h1 className="font-display text-3xl font-semibold tracking-tight">Goals & finance</h1>
        <p className="text-sm text-muted">
          Habit odds from your anchor track record; money projections from a Monte Carlo simulation of your monthly cash flow.
        </p>
      </header>

      {/* Section 1: Habit Goals */}
      {habitGoals.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">Habit goals</h2>
          <div className="grid gap-4 lg:grid-cols-2">
            {habitGoals.map((g) => (
              <Card key={g.slug} className="overflow-hidden p-0" interactive onClick={() => openGoalPage(g.slug)}>
                <div className="relative">
                  <Cover title={g.title} area={g.area} className="h-20 rounded-none" />
                  <span className="absolute right-3 top-3 grid h-7 w-7 place-items-center rounded-lg border border-white/15 bg-black/40 text-white backdrop-blur-xs">
                    <ArrowUpRight size={14} />
                  </span>
                </div>
                <div className="space-y-2 p-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <h3 className="text-base font-semibold">{g.title}</h3>
                    <span className="rounded-full bg-accent-soft px-2.5 py-0.5 font-mono text-xs font-semibold text-accent">
                      P(hit) {pct(g.odds.p_hit_target)}
                    </span>
                  </div>
                  <p className="text-xs text-muted">
                    {g.odds.done} done / {g.odds.missed} missed · rate {pct(g.odds.mean)} [{pct(g.odds.ci90[0])}–{pct(g.odds.ci90[1])}] · n={g.odds.n}
                  </p>
                  <OddsTrend t={trend.find((x) => x.slug === g.slug)} />
                </div>
              </Card>
            ))}
          </div>
        </section>
      )}

      {/* Section 2: Aligned Money Workspace (Left: Inputs + Ledger + Breakdown | Right: AI Money Coach) */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">Money workspace</h2>
            <p className="text-lg font-semibold">Manage cash flow on the left · talk with AI Money Coach on the right</p>
          </div>
          <Input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} className="w-44" />
        </div>

        {sum && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { k: "Income", v: money(sum.income), cls: "text-s-progress" },
              { k: "Spending", v: money(sum.spend), cls: "text-ink" },
              { k: "Net", v: money(sum.net), cls: sum.net >= 0 ? "text-s-progress" : "text-s-missed" },
              { k: "Savings rate", v: sum.savings_rate == null ? "—" : pct(sum.savings_rate), cls: "text-accent" },
              { k: "Waste", v: money(sum.by_necessity.waste), cls: "text-s-missed" },
            ].map(({ k, v, cls }) => (
              <div key={k} className="tile p-3.5">
                <p className="text-[11px] font-medium text-muted">{k}</p>
                <p className={cn("mt-1 font-display text-2xl font-semibold tabular-nums", cls)}>{v}</p>
              </div>
            ))}
          </div>
        )}

        <div className="grid gap-5 xl:grid-cols-12 xl:items-start">
          {/* Left: Inputs, Ledger & Category Breakdown */}
          <div className="space-y-4 xl:col-span-7">
            <Card className="space-y-4 p-4">
              <AddTransaction goals={fin} onSaved={onChanged} />
              <div className="border-t border-line pt-3">
                <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Recent entries</p>
                <Transactions sum={sum} onChanged={onChanged} />
              </div>
            </Card>

            <Card className="p-4">
              <h3 className="mb-2 text-sm font-semibold">Where it went</h3>
              <AppBars
                items={Object.entries(sum?.by_category ?? {}).map(([name, v]) => ({ name, minutes: v, hint: `${name}: ${money(v)}` }))}
                empty="No spending logged this month"
                format={money}
              />
              <p className="mt-2 text-[11px] text-muted">Bar = share of the largest spending category.</p>
            </Card>
          </div>

          {/* Right: AI Money Coach */}
          <div className="xl:sticky xl:top-20 xl:col-span-5">
            <MoneyChat onChanged={onChanged} />
          </div>
        </div>
      </section>

      {/* Section 3: Savings Goals & Cut Simulator */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">Savings & Monte Carlo simulator</h2>
            <p className="text-lg font-semibold">Finance goals</p>
          </div>
          {fin.length > 0 && (
            <label className="tile flex items-center gap-3 px-4 py-2 text-xs">
              <SlidersHorizontal size={13} className="text-accent" />
              <span className="text-muted">What if I cut</span>
              <input
                type="range"
                min={0}
                max={Math.max(20000, (fin[0]?.waste_monthly_avg ?? 0) * 3)}
                step={500}
                value={cut ?? 0}
                onChange={(e) => setCut(Number(e.target.value))}
                className="accent-accent"
              />
              <b className="w-24 text-right font-mono tabular-nums text-ink">{money(cut ?? 0)}/mo</b>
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
    bands: [{ series: [1, 3], fill: "rgba(161,139,255,0.14)" }],
  }), []);
  if (!data || !t?.points.some((p) => p.n > 0)) {
    return <p className="py-6 text-center text-xs text-muted">The trend appears once goal slots have been done or missed.</p>;
  }
  return <Chart data={data} opts={opts} height={140} />;
}

function FinanceGoalCard({ g }: { g: FinGoal }) {
  const data = useMemo<uPlot.AlignedData>(() => {
    const now = Date.now() / 1000;
    const xs = [now, ...g.fan.map((f) => now + f.month * 30.4 * 86400)];
    const start = [g.saved];
    return [
      xs,
      start.concat(g.fan.map((f) => f.p90)),
      start.concat(g.fan.map((f) => f.p50)),
      start.concat(g.fan.map((f) => f.p10)),
      start.concat(g.fan_with_cut.map((f) => f.p50)),
      xs.map(() => g.target),
    ];
  }, [g]);

  const opts = useMemo<Omit<uPlot.Options, "width" | "height">>(() => ({
    legend: { show: true }, cursor: { y: false },
    axes: [axis(), { ...axis(), size: 70, values: (_u, v) => v.map((x) => `₹${Math.round(x / 1000)}k`) }],
    series: [
      {},
      { label: "90th", stroke: "transparent" },
      { label: "Median", stroke: css("--color-accent"), width: 2 },
      { label: "10th", stroke: "transparent" },
      { label: "With cut", stroke: css("--color-s-progress"), width: 2, dash: [5, 4] },
      { label: "Target", stroke: css("--color-s-missed"), width: 1, dash: [2, 3] },
    ],
    bands: [{ series: [1, 3], fill: "rgba(161,139,255,0.14)" }],
  }), []);

  const progressPct = Math.min(100, Math.round((g.saved / Math.max(1, g.target)) * 100));

  return (
    <Card className="space-y-3">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-base font-semibold">{g.title}</h4>
        <span className="font-mono text-xs tabular-nums text-muted">
          {money(g.saved)} / {money(g.target)} · by {new Date(g.target_date).toLocaleDateString([], { month: "short", year: "numeric" })}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-hover">
        <div className="h-full rounded-full bg-a-money" style={{ width: `${progressPct}%` }} />
      </div>
      {g.enough_data ? (
        <>
          <p className="text-sm">
            P(hit) <b>{pct(g.p_hit ?? 0)}</b>
            {g.cut > 0 && (
              <> → <b className="text-s-progress">{pct(g.p_hit_with_cut ?? 0)}</b> if you cut {money(g.cut)}/month</>
            )}
          </p>
          <p className="text-[11px] text-muted">
            Avg net {money(g.monthly_net_mean)}/month · {g.months_left} months left · assumes {g.assumption}
          </p>
          {g.fan.length > 0 && <Chart data={data} opts={opts} height={180} />}
        </>
      ) : (
        <p className="text-xs text-muted">No odds yet: {g.reason}. Log income and spending for a couple of months; no guesses until then.</p>
      )}
    </Card>
  );
}

function NewFinanceGoal({ onSaved }: { onSaved: () => void }) {
  const [f, setF] = useState({ title: "", target_amount: "", target_date: "", saved_amount: "0" });
  const [error, setError] = useState<string | null>(null);
  return (
    <Card className="border-dashed space-y-3">
      <h4 className="text-sm font-semibold">New finance goal</h4>
      <div className="grid gap-2.5 sm:grid-cols-2">
        <Label text="Name"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Emergency fund" /></Label>
        <Label text="Target (₹)"><Input type="number" value={f.target_amount} onChange={(e) => setF({ ...f, target_amount: e.target.value })} /></Label>
        <Label text="By"><Input type="date" value={f.target_date} onChange={(e) => setF({ ...f, target_date: e.target.value })} /></Label>
        <Label text="Already saved (₹)"><Input type="number" value={f.saved_amount} onChange={(e) => setF({ ...f, saved_amount: e.target.value })} /></Label>
      </div>
      <ErrorText error={error} />
      <Button
        variant="primary"
        disabled={!f.title || !f.target_amount || !f.target_date}
        onClick={() => api("/finance/goals", {
          json: {
            slug: f.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""),
            title: f.title,
            target_amount: Number(f.target_amount),
            target_date: f.target_date,
            saved_amount: Number(f.saved_amount || 0),
          },
        }).then(() => { setF({ title: "", target_amount: "", target_date: "", saved_amount: "0" }); onSaved(); }).catch((e) => setError(e.message))}
      >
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
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h4 className="text-sm font-semibold">Log entry</h4>
        <span className="text-[11px] text-muted">Check impact before saving</span>
      </div>
      <div className="grid gap-2 sm:grid-cols-6">
        <Input type="date" value={f.occurred_on} onChange={(e) => set("occurred_on", e.target.value)} className="sm:col-span-2" />
        <Input type="number" placeholder="Amount ₹" value={f.amount} onChange={(e) => set("amount", e.target.value)} />
        <Input placeholder="Category" value={f.category} onChange={(e) => set("category", e.target.value)} />
        <Select value={f.goal_slug} onChange={(e) => set("goal_slug", e.target.value)} className="sm:col-span-2">
          <option value="">Not towards a goal</option>
          {goals.map((g) => <option key={g.slug} value={g.slug}>→ {g.title}</option>)}
        </Select>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Choice value={f.direction} onChange={(v) => set("direction", v)} options={[{ value: "expense", label: "Expense" }, { value: "income", label: "Income" }]} />
        {f.direction === "expense" && (
          <Choice value={f.necessity} onChange={(v) => set("necessity", v)} options={[{ value: "essential", label: "Essential" }, { value: "useful", label: "Useful" }, { value: "waste", label: "Waste" }]} />
        )}
        <Input placeholder="Note" value={f.note} onChange={(e) => set("note", e.target.value)} className="min-w-40 flex-1" />
      </div>
      {checks && (
        <ul className="space-y-0.5 rounded-xl border border-line bg-surface-2 p-2.5 text-xs">
          {checks.map((c, i) => <li key={i} className={c.level === "warn" ? "text-goal" : "text-muted"}>• {c.message}</li>)}
        </ul>
      )}
      <ErrorText error={error} />
      <div className="flex gap-2">
        <Button disabled={!f.amount} onClick={() => api<{ checks: Check[] }>("/verify/transaction", { json: body() }).then((r) => setChecks(r.checks)).catch((e) => setError(e.message))}>
          Check impact
        </Button>
        <Button variant="primary" disabled={!checks} onClick={() => api("/finance/transactions", { json: body() }).then(() => { setF(blank); setChecks(null); onSaved(); }).catch((e) => setError(e.message))}>
          Save entry
        </Button>
      </div>
    </div>
  );
}

function Transactions({ sum, onChanged }: { sum: Summary | null; onChanged: () => void }) {
  if (!sum?.transactions.length) return <p className="text-xs text-muted">No transactions logged this month.</p>;
  return (
    <div className="max-h-72 overflow-y-auto">
      <table className="w-full text-sm">
        <tbody>
          {sum.transactions.map((t) => {
            const pillCls = t.goal_id
              ? "bg-a-money/15 text-a-money"
              : t.direction === "income"
                ? "bg-s-progress/15 text-s-progress"
                : t.necessity === "waste"
                  ? "bg-s-missed/15 text-s-missed"
                  : "bg-surface-2 text-muted";
            return (
              <tr key={t.id} className="border-t border-line/70">
                <td className="py-2 font-mono text-xs text-muted">{t.occurred_on.slice(5)}</td>
                <td className="py-2 text-xs font-medium">
                  {t.category}
                  {t.note && <span className="font-normal text-muted"> · {t.note}</span>}
                </td>
                <td className="py-2">
                  <span className={cn("rounded-full px-2 py-0.5 text-[10px] font-medium", pillCls)}>
                    {t.goal_id ? "to goal" : t.direction === "income" ? "income" : t.necessity}
                  </span>
                </td>
                <td className={cn("py-2 text-right font-mono text-xs font-semibold tabular-nums", t.direction === "income" && "text-s-progress")}>
                  {t.direction === "income" ? "+" : "−"}{money(t.amount)}
                </td>
                <td className="py-2 text-right">
                  <button
                    aria-label="Delete"
                    onClick={() => api(`/finance/transactions/${t.id}`, { method: "DELETE" }).then(onChanged)}
                    className="rounded p-1 text-muted transition hover:bg-hover hover:text-s-missed"
                  >
                    <Trash2 size={13} />
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

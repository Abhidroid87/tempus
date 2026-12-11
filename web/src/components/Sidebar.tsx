import {
  BarChart3, Brain, CalendarRange, ChevronsLeft, ChevronsRight, Clock3,
  FlaskConical, LayoutDashboard, LayoutList, Maximize2, MessageCircle,
  Palette, PiggyBank, SquareKanban, X,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { Block } from "../api";
import type { View } from "../lib/router";
import { go, openTaskPage } from "../lib/router";
import { STATUS, blockStatus } from "../lib/status";
import { cn } from "./ui";

const GROUPS: { title: string; items: { view: View; label: string; icon: typeof Palette }[] }[] = [
  {
    title: "Workspace",
    items: [
      { view: "today", label: "Dashboard", icon: LayoutDashboard },
      { view: "tracker", label: "Time tracker", icon: Clock3 },
      { view: "tasks", label: "Tasks", icon: SquareKanban },
      { view: "calendar", label: "Calendar", icon: CalendarRange },
      { view: "chat", label: "Assistant", icon: MessageCircle },
    ],
  },
  {
    title: "Mind & Strategy",
    items: [
      { view: "plans", label: "Plans & backlog", icon: LayoutList },
      { view: "goals", label: "Goals & money", icon: PiggyBank },
      { view: "playbook", label: "Playbook", icon: FlaskConical },
      { view: "analytics", label: "Analytics", icon: BarChart3 },
      { view: "memory", label: "Profile & memory", icon: Brain },
    ],
  },
];

const KEY = "tempus.sidebar";

export function Sidebar({
  view, current, mobileOpen, onCloseMobile, onFocus,
}: {
  view: View;
  current: Block | null;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onFocus: () => void;
}) {
  const [small, setSmall] = useState(() => {
    try { return localStorage.getItem(KEY) === "1"; } catch { return false; }
  });
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 15_000);
    return () => { clearInterval(id); };
  }, []);

  const toggle = () => {
    const next = !small;
    try { localStorage.setItem(KEY, next ? "1" : "0"); } catch { /* ignore */ }
    setSmall(next);
  };

  const active = (v: View) => view === v || (v === "tasks" && (view === "task" || view === "goal"));
  const st = current ? blockStatus(current, new Date(now)) : null;
  const stColor = st ? STATUS[st].color : "var(--color-muted)";
  const minLeft = current ? Math.max(0, Math.round((new Date(current.end_at).getTime() - now) / 60000)) : 0;

  const navBody = (compact: boolean) => (
    <div className="flex h-full flex-col">
      <div className={cn("flex items-center px-3 pt-4 pb-3", compact ? "justify-center" : "justify-between")}>
        <button onClick={() => { go("today"); onCloseMobile(); }} className="flex items-center gap-2.5 text-left">
          <span className="relative grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-accent to-[color-mix(in_srgb,var(--color-accent)_55%,#000)] text-sm font-bold text-on-accent shadow-[0_0_20px_-4px] shadow-accent">
            T
          </span>
          {!compact && (
            <span className="leading-none">
              <span className="block font-display text-[17px] font-semibold tracking-tight">Tempus</span>
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Personal OS</span>
            </span>
          )}
        </button>
        {!compact && (
          <button aria-label="Collapse sidebar" onClick={toggle} className="hidden rounded-lg p-1.5 text-muted transition hover:bg-hover hover:text-ink lg:inline-flex">
            <ChevronsLeft size={16} />
          </button>
        )}
        <button aria-label="Close navigation" onClick={onCloseMobile} className="rounded-lg p-1.5 text-muted hover:bg-hover hover:text-ink lg:hidden">
          <X size={17} />
        </button>
      </div>

      {compact && (
        <div className="mb-2 flex justify-center">
          <button aria-label="Expand sidebar" onClick={toggle} className="rounded-lg p-1.5 text-muted transition hover:bg-hover hover:text-ink">
            <ChevronsRight size={16} />
          </button>
        </div>
      )}

      <div className="flex-1 space-y-5 overflow-y-auto px-2.5 py-2">
        {GROUPS.map((g) => (
          <div key={g.title} className="space-y-1">
            {!compact && (
              <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-muted/80">
                {g.title}
              </p>
            )}
            <ul className="space-y-0.5">
              {g.items.map(({ view: v, label, icon: Icon }) => {
                const isOn = active(v);
                return (
                  <li key={v}>
                    <button
                      title={label}
                      onClick={() => { go(v); onCloseMobile(); }}
                      className={cn(
                        "group relative flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-[13.5px] transition-all",
                        compact && "justify-center px-0",
                        isOn
                          ? "bg-accent-soft/80 font-medium text-ink shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-accent)_32%,transparent)]"
                          : "text-muted hover:bg-hover hover:text-ink",
                      )}
                    >
                      {isOn && !compact && (
                        <span className="absolute left-0 top-1/2 h-4 w-[3px] -translate-y-1/2 rounded-r-full bg-accent" />
                      )}
                      <Icon size={16} className={cn("shrink-0 transition", isOn ? "text-accent" : "text-muted group-hover:text-ink")} />
                      {!compact && <span className="truncate">{label}</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>

      <div className="space-y-2 border-t border-line p-2.5">
        {current && (
          <div
            className={cn(
              "rounded-xl border p-2.5 transition",
              compact ? "flex justify-center p-2" : "space-y-1.5",
            )}
            style={{
              borderColor: `color-mix(in srgb, ${stColor} 40%, transparent)`,
              background: `color-mix(in srgb, ${stColor} 9%, var(--color-paper))`,
            }}
          >
            {compact ? (
              <button onClick={onFocus} title={`${current.title} · ${minLeft}m left`} className="relative grid h-7 w-7 place-items-center">
                <span className={cn("h-2.5 w-2.5 rounded-full", st === "progress" && "animate-pulse")} style={{ background: stColor }} />
              </button>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider" style={{ color: stColor }}>
                    <span className={cn("h-1.5 w-1.5 rounded-full", st === "progress" && "animate-pulse")} style={{ background: stColor }} />
                    {STATUS[st!].label}
                  </span>
                  <span className="text-[11px] font-medium tabular-nums text-muted">{minLeft}m left</span>
                </div>
                <button
                  onClick={() => { if (current.task_id) { openTaskPage(current.task_id); onCloseMobile(); } }}
                  className="block w-full truncate text-left text-xs font-medium text-ink hover:underline"
                >
                  {current.title}
                </button>
                <button
                  onClick={onFocus}
                  className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-paper/70 py-1 text-[11px] font-medium text-ink transition hover:border-accent/40 hover:text-accent"
                >
                  <Maximize2 size={11} /> Focus mode
                </button>
              </>
            )}
          </div>
        )}

        <button
          title="Accent colour & sky"
          onClick={() => window.dispatchEvent(new Event("tempus:appearance-open"))}
          className={cn(
            "flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-xs text-muted transition hover:bg-hover hover:text-ink",
            compact && "justify-center px-0",
          )}
        >
          <Palette size={15} className="shrink-0" />
          {!compact && <span>Accent colour</span>}
        </button>
      </div>
    </div>
  );

  return (
    <>
      <aside
        className={cn(
          "sticky top-0 hidden h-screen shrink-0 border-r border-line bg-paper/95 backdrop-blur transition-all duration-200 lg:block",
          small ? "w-[68px]" : "w-[228px]",
        )}
      >
        {navBody(small)}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-xs" onClick={onCloseMobile} />
          <aside className="relative z-10 h-full w-64 border-r border-line bg-paper shadow-2xl">
            {navBody(false)}
          </aside>
        </div>
      )}
    </>
  );
}

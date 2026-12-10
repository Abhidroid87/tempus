import { BarChart3, Brain, CalendarRange, Clock3, LayoutDashboard, LayoutList, MessageCircle, Moon, MoonStar, PiggyBank, Plus, Search, SquareKanban, Sun, SunMedium, FlaskConical } from "lucide-react";
import { useState } from "react";
import type { View } from "../lib/router";
import { go } from "../lib/router";
import { cycleTheme, getTheme, type Theme } from "../lib/theme";
import { AiBell } from "./AiBell";
import { cn } from "./ui";

const ITEMS: { view: View; label: string; icon: typeof Sun }[] = [
  { view: "today", label: "Dashboard", icon: LayoutDashboard },
  { view: "tracker", label: "Tracker", icon: Clock3 },
  { view: "tasks", label: "Tasks", icon: SquareKanban },
  { view: "chat", label: "Chat", icon: MessageCircle },
  { view: "calendar", label: "Calendar", icon: CalendarRange },
  { view: "plans", label: "Plans", icon: LayoutList },
  { view: "goals", label: "Goals & money", icon: PiggyBank },
  { view: "playbook", label: "Playbook", icon: FlaskConical },
  { view: "analytics", label: "Analytics", icon: BarChart3 },
  { view: "memory", label: "Memory", icon: Brain },
];

// Pages as pills along the top (the owner's reference dashboard), with search, review, theme,
// notifications and quick add on the right. Collapses to icons on narrow screens.
export function TopNav({ view, version, onReview, onPalette, onAdd, onChanged, onChat }: {
  view: View; version: number; onReview: () => void; onPalette: () => void; onAdd: () => void;
  onChanged: () => void; onChat: (prefill: string) => void;
}) {
  const [theme, setTheme] = useState<Theme>(getTheme());
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : SunMedium;
  const icon = "grid h-9 w-9 place-items-center rounded-full bg-paper text-ink/70 shadow-sm transition hover:text-accent";
  const active = (v: View) => view === v || (v === "tasks" && (view === "task" || view === "goal"));
  return (
    <header className="sticky top-0 z-30 px-4 pt-3 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1400px] items-center gap-3 rounded-xl border border-line bg-paper/85 px-3 py-2 backdrop-blur">
        <button onClick={() => go("today")} className="flex shrink-0 items-center gap-2 pl-1 pr-2">
          <span className="grid h-8 w-8 place-items-center rounded-xl bg-gradient-to-br from-accent to-[#b06cf4] text-sm font-bold text-white">T</span>
          <span className="hidden font-display text-lg sm:block">Tempus</span>
        </button>
        <nav className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto [scrollbar-width:none]">
          {ITEMS.map(({ view: v, label, icon: Icon }) => (
            <button key={v} onClick={() => go(v)} title={label}
              className={cn("flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition",
                active(v) ? "bg-accent text-white shadow-[0_6px_16px_-8px] shadow-accent" : "text-ink/70 hover:bg-hover hover:text-ink")}>
              <Icon size={15} /> <span className="hidden lg:inline">{label}</span>
            </button>
          ))}
        </nav>
        <div className="flex shrink-0 items-center gap-1.5">
          <button className={icon} onClick={onPalette} title="Search & commands (Ctrl K)"><Search size={16} /></button>
          <button className={icon} onClick={onReview} title="End-of-day review"><MoonStar size={16} /></button>
          <button className={icon} onClick={() => setTheme(cycleTheme())} title={`Theme: ${theme}`}><ThemeIcon size={16} /></button>
          <div className="rounded-full bg-paper shadow-sm"><AiBell version={version} onChanged={onChanged} onChat={onChat} /></div>
          <button onClick={onAdd} title="Add a task" className="grid h-9 w-9 place-items-center rounded-full bg-accent text-white shadow-[0_6px_16px_-6px] shadow-accent transition hover:brightness-110">
            <Plus size={17} />
          </button>
        </div>
      </div>
    </header>
  );
}

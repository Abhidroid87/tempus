import { BarChart3, Brain, CalendarRange, ChevronsLeft, ChevronsRight, Command, LayoutDashboard, LayoutList, MessageCircle, Moon, PiggyBank, SquareKanban, Sun, SunMedium } from "lucide-react";
import { useState } from "react";
import type { View } from "../lib/router";
import { go } from "../lib/router";
import { cycleTheme, getTheme, type Theme } from "../lib/theme";
import { cn } from "./ui";

const ITEMS: { view: View; label: string; icon: typeof Sun }[] = [
  { view: "today", label: "Dashboard", icon: LayoutDashboard }, { view: "chat", label: "Chat", icon: MessageCircle },
  { view: "tasks", label: "Tasks", icon: SquareKanban }, { view: "calendar", label: "Calendar", icon: CalendarRange },
  { view: "plans", label: "Plans & backlog", icon: LayoutList }, { view: "goals", label: "Goals & finance", icon: PiggyBank },
  { view: "analytics", label: "Analytics", icon: BarChart3 }, { view: "memory", label: "What Tempus knows", icon: Brain },
];
const KEY = "tempus.sidebar";

export function Sidebar({ view, onReview, onPalette }: { view: View; onReview: () => void; onPalette: () => void }) {
  const [small, setSmall] = useState(() => localStorage.getItem(KEY) === "1");
  const [theme, setTheme] = useState<Theme>(getTheme());
  const toggle = () => { localStorage.setItem(KEY, small ? "0" : "1"); setSmall(!small); };
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : SunMedium;
  const item = "flex w-full items-center gap-2.5 rounded-aw px-2.5 py-2 text-sm transition";
  return (
    <nav className={cn("sticky top-0 flex h-screen shrink-0 flex-col border-r border-line bg-paper p-2 transition-all", small ? "w-14" : "w-56")}>
      <div className="mb-3 flex items-center justify-between px-1.5 pt-1">
        {!small && <span className="font-display text-lg">Tempus</span>}
        <button aria-label={small ? "Expand sidebar" : "Collapse sidebar"} onClick={toggle} className="rounded p-1 text-muted hover:bg-hover">
          {small ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
        </button>
      </div>
      <ul className="space-y-0.5">
        {ITEMS.map(({ view: v, label, icon: Icon }) => (
          <li key={v}>
            <button title={label} onClick={() => go(v)} className={cn(item, view === v ? "bg-accent/10 font-medium text-accent" : "text-ink hover:bg-hover")}>
              <Icon size={17} className="shrink-0" />{!small && label}
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-auto space-y-0.5">
        <button title="End-of-day review" onClick={onReview} className={cn(item, "hover:bg-hover")}><Moon size={17} className="shrink-0" />{!small && "End-of-day review"}</button>
        <button title="Command palette (Ctrl+K)" onClick={onPalette} className={cn(item, "hover:bg-hover")}>
          <Command size={17} className="shrink-0" />{!small && <span className="flex flex-1 justify-between">Commands <kbd className="text-[11px] text-muted">Ctrl K</kbd></span>}
        </button>
        <button title={`Theme: ${theme}`} onClick={() => setTheme(cycleTheme())} className={cn(item, "hover:bg-hover")}>
          <ThemeIcon size={17} className="shrink-0" />{!small && <span className="capitalize">Theme: {theme}</span>}
        </button>
      </div>
    </nav>
  );
}

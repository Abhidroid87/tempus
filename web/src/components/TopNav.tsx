import { Menu, Plus, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { clock12 } from "../api";
import { getCelestialState } from "../lib/celestial";
import type { View } from "../lib/router";
import { AiBell } from "./AiBell";
import { AppearancePicker } from "./AppearancePicker";

const LABELS: Record<View, string> = {
  today: "Dashboard",
  tracker: "Time tracker",
  tasks: "Tasks",
  chat: "Assistant",
  calendar: "Calendar",
  plans: "Plans & backlog",
  goals: "Goals & money",
  playbook: "Playbook",
  analytics: "Analytics",
  memory: "Profile & memory",
  task: "Task details",
  goal: "Goal details",
};

export function TopNav({
  view, version, onPalette, onAdd, onChanged, onChat, onMenu,
}: {
  view: View;
  version: number;
  onReview?: () => void;
  onPalette: () => void;
  onAdd: () => void;
  onChanged: () => void;
  onChat: (prefill: string) => void;
  onMenu?: () => void;
}) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 15_000);
    return () => { clearInterval(id); };
  }, []);

  const cel = getCelestialState(now);
  const timeStr = clock12(now);

  return (
    <header className="sticky top-0 z-30 border-b border-line/80 bg-wash/80 px-4 py-2.5 backdrop-blur-xl sm:px-6">
      <div className="mx-auto flex max-w-[1440px] items-center gap-3">
        {onMenu && (
          <button
            onClick={onMenu}
            aria-label="Open menu"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-line bg-paper text-ink/80 hover:border-accent/40 hover:text-ink lg:hidden"
          >
            <Menu size={17} />
          </button>
        )}

        <div className="flex min-w-0 items-center gap-3">
          <span className="truncate text-sm font-semibold tracking-tight text-ink">{LABELS[view]}</span>
          <span className="hidden h-4 w-px bg-line sm:block" />
          <div
            className="hidden items-center gap-2 rounded-full border border-line bg-paper/90 px-2.5 py-1 text-xs sm:inline-flex"
            title={`${cel.phaseLabel} · ${cel.nextEvent}`}
          >
            <CelestialOrbMini isDay={cel.isDay} color={cel.skyPalette.orb} glow={cel.skyPalette.glow} />
            <span className="font-medium tabular-nums text-ink">{timeStr}</span>
            <span className="text-muted">· {cel.phaseLabel}</span>
            <span className="hidden text-muted/75 md:inline">· {cel.nextEvent}</span>
          </div>
        </div>

        <div className="ml-auto flex shrink-0 items-center gap-2">
          <button
            onClick={onPalette}
            title="Search & commands (Ctrl K)"
            className="flex h-9 items-center gap-2 rounded-xl border border-line bg-paper px-3 text-xs text-muted transition hover:border-accent/40 hover:text-ink"
          >
            <Search size={14} />
            <span className="hidden sm:inline">Search</span>
            <kbd className="hidden rounded border border-line bg-wash px-1.5 py-0.5 font-mono text-[10px] text-muted sm:inline">
              ⌘K
            </kbd>
          </button>

          <AppearancePicker />

          <div className="rounded-xl border border-line bg-paper">
            <AiBell version={version} onChanged={onChanged} onChat={onChat} />
          </div>

          <button
            onClick={onAdd}
            title="Add a task"
            className="flex h-9 items-center gap-1.5 rounded-xl bg-accent px-3 text-xs font-semibold text-on-accent shadow-[0_6px_18px_-6px] shadow-accent transition hover:brightness-110"
          >
            <Plus size={15} />
            <span className="hidden sm:inline">New task</span>
          </button>
        </div>
      </div>
    </header>
  );
}

function CelestialOrbMini({ isDay, color, glow }: { isDay: boolean; color: string; glow: string }) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" className="shrink-0">
      <defs>
        <radialGradient id="mini-orb" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor={color} />
          <stop offset="100%" stopColor={glow} stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx="8" cy="8" r="7" fill="url(#mini-orb)" opacity="0.5" />
      {isDay ? (
        <circle cx="8" cy="8" r="3.6" fill={color} />
      ) : (
        <path d="M10.4 4.2A4.2 4.2 0 1 0 11.8 11a3.4 3.4 0 0 1-1.4-6.8Z" fill={color} />
      )}
    </svg>
  );
}

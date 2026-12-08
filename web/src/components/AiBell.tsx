import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AiActivity } from "../api";
import { api } from "../api";
import { ActivityRow } from "../views/MemoryView";
import { go } from "../lib/router";

// Notifications instead of a chat log: what the AI did on its own since you last looked.
export function AiBell({ version }: { version: number }) {
  const [acts, setActs] = useState<AiActivity[]>([]);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { api<AiActivity[]>("/ai/activity?limit=15").then(setActs).catch(() => undefined); }, [version, open]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const unseen = acts.filter((a) => !a.seen).length;
  return (
    <div className="relative" ref={box}>
      <button aria-label="What Tempus did" className="relative rounded-aw p-2 hover:bg-hover"
        onClick={() => { setOpen(!open); if (!open && unseen) void api("/ai/activity/seen", { method: "POST" }); }}>
        <Bell size={16} />
        {unseen > 0 && <span className="absolute -right-0.5 -top-0.5 rounded-full bg-accent px-1 text-[10px] font-medium text-paper">{unseen}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-1 w-96 rounded-aw border border-line bg-paper p-2 text-sm shadow-xl">
          <p className="px-2 pb-1 text-xs font-medium uppercase tracking-wide text-muted">What Tempus did</p>
          {acts.length === 0 && <p className="px-2 py-3 text-muted">Nothing yet.</p>}
          {acts.map((a) => <ActivityRow key={a.id} a={a} />)}
          <button className="mt-1 w-full rounded-aw px-2 py-1.5 text-left text-xs text-accent hover:bg-hover" onClick={() => { setOpen(false); go("memory"); }}>
            Everything Tempus knows →
          </button>
        </div>
      )}
    </div>
  );
}

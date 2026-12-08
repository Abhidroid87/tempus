import { Command } from "cmdk";
import { useEffect, useState } from "react";
import type { Task } from "../api";

// Ctrl/Cmd+K, built on cmdk (the palette behind Linear/Vercel-style UIs). Actions are passed in
// so the palette stays dumb: it only filters and runs them.
export interface PaletteAction { id: string; label: string; group: string; hint?: string; run: () => void }

export function CommandPalette({ actions, tasks, onOpenTask }: { actions: PaletteAction[]; tasks: Task[]; onOpenTask: (id: number) => void }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((o) => !o); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const groups = [...new Set(actions.map((a) => a.group))];
  const run = (fn: () => void) => { setOpen(false); fn(); };
  return (
    <Command.Dialog open={open} onOpenChange={setOpen} label="Command palette"
      overlayClassName="fixed inset-0 z-40 bg-black/30"
      contentClassName="fixed left-1/2 top-[14vh] z-50 w-[92vw] max-w-xl -translate-x-1/2 overflow-hidden rounded-aw border border-line bg-paper shadow-2xl">
      <Command.Input autoFocus placeholder="Type a command or search tasks…" className="w-full border-b border-line bg-transparent px-4 py-3 text-sm outline-none" />
      <Command.List className="max-h-[50vh] overflow-y-auto p-1.5">
        <Command.Empty className="px-3 py-6 text-center text-sm text-muted">Nothing found.</Command.Empty>
        {groups.map((g) => (
          <Command.Group key={g} heading={g} className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:text-muted">
            {actions.filter((a) => a.group === g).map((a) => (
              <Command.Item key={a.id} value={`${a.label} ${a.hint ?? ""}`} onSelect={() => run(a.run)}
                className="flex cursor-pointer items-center justify-between rounded-aw px-2 py-2 text-sm data-[selected=true]:bg-hover">
                {a.label}{a.hint && <span className="text-[11px] text-muted">{a.hint}</span>}
              </Command.Item>
            ))}
          </Command.Group>
        ))}
        <Command.Group heading="Tasks" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:text-muted">
          {tasks.map((t) => (
            <Command.Item key={t.id} value={`task ${t.title}`} onSelect={() => run(() => onOpenTask(t.id))}
              className="flex cursor-pointer items-center justify-between rounded-aw px-2 py-2 text-sm data-[selected=true]:bg-hover">
              {t.title}<span className="text-[11px] text-muted">T{t.tier} · {t.status}</span>
            </Command.Item>
          ))}
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}

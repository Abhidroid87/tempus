import { ExternalLink } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as vis from "vis-network/standalone";
import { api } from "../api";
import { Button, Card, Choice } from "../components/ui";

// The Obsidian brain, live from Postgres, drawn with vis-network (same family as the timeline).
// Colours match the Graph View groups `tempus graph` installs; any node opens its Obsidian note.
interface GNode { id: string; label: string; group: string; path: string | null; title: string }
interface GEdge { from: string; to: string; label: string }
const GROUPS: Record<string, { color: string; label: string }> = {
  goal: { color: "#E8A33D", label: "Goals" }, task1: { color: "#F0703C", label: "Tier 1" }, task2: { color: "#4C8BF5", label: "Tasks" },
  task3: { color: "#8BB4F7", label: "Tier 3" }, task_done: { color: "#B0BEC5", label: "Done" }, decision: { color: "#A05EF0", label: "Decisions" },
  friction: { color: "#E5534B", label: "Friction" }, memory: { color: "#2BB5A0", label: "Memory" },
};

export function GraphView({ vaultName, version }: { vaultName: string; version: number }) {
  const host = useRef<HTMLDivElement>(null);
  const [data, setData] = useState<{ nodes: GNode[]; edges: GEdge[] } | null>(null);
  const [sel, setSel] = useState<GNode | null>(null);
  const [filter, setFilter] = useState("all");
  useEffect(() => { api<{ nodes: GNode[]; edges: GEdge[] }>("/graph").then(setData); }, [version]);

  useEffect(() => {
    if (!host.current || !data) return;
    const keep = (n: GNode) => filter === "all" || (filter === "open" ? n.group !== "task_done" : n.group === "goal" || n.group === "friction" || n.group === "decision");
    const nodes = data.nodes.filter(keep);
    const ids = new Set(nodes.map((n) => n.id));
    const dark = document.documentElement.dataset.theme === "dark";
    const net = new vis.Network(host.current, {
      nodes: new vis.DataSet(nodes.map((n) => ({ ...n, shape: "dot", size: n.group === "goal" ? 22 : n.group === "friction" ? 16 : 10,
        color: { background: GROUPS[n.group]?.color ?? "#999", border: GROUPS[n.group]?.color ?? "#999" }, font: { color: dark ? "#dce0e8" : "#3c4257", size: 12 } }))),
      edges: new vis.DataSet(data.edges.filter((e) => ids.has(e.from) && ids.has(e.to)).map((e, i) => ({ id: i, ...e, arrows: "to",
        color: { color: dark ? "#555b6a" : "#c9ced8" }, font: { size: 9, color: dark ? "#969cac" : "#8a90a2", strokeWidth: 0 } }))),
    }, { physics: { stabilization: { iterations: 150 }, barnesHut: { springLength: 120 } }, interaction: { hover: true, tooltipDelay: 150 } });
    net.on("click", (p: { nodes: string[] }) => setSel(data.nodes.find((n) => n.id === p.nodes[0]) ?? null));
    net.once("stabilizationIterationsDone", () => net.setOptions({ physics: false })); // then it stays still: no idle CPU
    return () => net.destroy();
  }, [data, filter]);

  const open = (path: string) => `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(path)}`;
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl">Knowledge graph</h2>
          <p className="text-sm text-muted">{data ? `${data.nodes.length} nodes · ${data.edges.length} links` : "Loading…"} · the same graph your Obsidian vault holds</p>
        </div>
        <Choice value={filter} onChange={setFilter} options={[{ value: "all", label: "Everything" }, { value: "open", label: "Open work" }, { value: "core", label: "Goals, decisions, friction" }]} />
      </header>
      <div className="grid gap-4 lg:grid-cols-4">
        <Card className="h-[68vh] p-0 lg:col-span-3"><div ref={host} className="h-full w-full" /></Card>
        <div className="space-y-4">
          <Card>
            <h3 className="mb-2 text-sm">Legend</h3>
            <ul className="space-y-1 text-sm">{Object.entries(GROUPS).map(([k, g]) => (
              <li key={k} className="flex items-center gap-2"><i className="inline-block h-3 w-3 rounded-full" style={{ background: g.color }} />{g.label}</li>
            ))}</ul>
          </Card>
          <Card>
            {sel ? (
              <div className="space-y-2 text-sm">
                <p className="font-display text-base">{sel.label}</p>
                <p className="text-muted">{GROUPS[sel.group]?.label} · {sel.title}</p>
                {sel.path && <a href={open(sel.path)}><Button><ExternalLink size={14} /> Open in Obsidian</Button></a>}
              </div>
            ) : <p className="text-sm text-muted">Click a node to see it and open its note in Obsidian.</p>}
          </Card>
        </div>
      </div>
    </div>
  );
}

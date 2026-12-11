// Accent colour (presets or any colour) and the sky location for the sun & moon dome. Saved on the PC; the
// phone follows on its next sync. Opens from the top bar's palette button or Ctrl K → "Accent colour".
import { Check, LocateFixed, Palette, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { loadAppearance, saveAppearance, type Appearance } from "../lib/theme";
import { cn } from "./ui";

const FALLBACK: Record<string, string> = {
  white: "#ededed", mint: "#93fdb5", blue: "#4daaff", violet: "#9e8cfc", cyan: "#8ae8ff",
  yellow: "#ffef5c", coral: "#f16153", pink: "#ff639c", orange: "#ffa55c", lime: "#c4f042",
};

export function AppearancePicker() {
  const [open, setOpen] = useState(false);
  const [a, setA] = useState<Appearance | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    void loadAppearance().then(setA);
    const show = () => setOpen(true);
    window.addEventListener("tempus:appearance-open", show);
    return () => window.removeEventListener("tempus:appearance-open", show);
  }, []);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const save = async (patch: Parameters<typeof saveAppearance>[0], msg = "Saved · your phone follows on its next sync") => {
    setBusy(true);
    try { setA(await saveAppearance(patch)); setNote(msg); } catch (e) { setNote(String((e as Error).message || e)); } finally { setBusy(false); }
  };

  const locate = () => {
    if (!("geolocation" in navigator)) { setNote("This browser can't share its location."); return; }
    setNote("Locating…");
    navigator.geolocation.getCurrentPosition(
      (p) => void save({ sky: { lat: p.coords.latitude, lon: p.coords.longitude } }, "Sky set to your location (phone too)"),
      () => setNote("Location was blocked. Times stay a guess from your time zone."),
      { timeout: 10_000, maximumAge: 86_400_000 },
    );
  };

  const presets = a?.presets ?? FALLBACK;
  const current = a?.accent ?? "#ededed";

  return (
    <div className="relative" ref={box}>
      <button
        onClick={() => setOpen((o) => !o)}
        title="Accent colour & sky"
        aria-label="Accent colour and sky"
        className="grid h-9 w-9 place-items-center rounded-xl border border-line bg-paper text-ink/75 transition hover:border-accent/40 hover:text-accent"
      >
        <Palette size={16} />
      </button>
      {open && (
        <div className="rise absolute right-0 top-11 z-50 w-[min(300px,calc(100vw-2rem))] space-y-3 rounded-2xl border border-line bg-paper p-4 shadow-2xl">
          <div className="flex items-center justify-between">
            <p className="tb-label">Accent colour</p>
            <button onClick={() => setOpen(false)} aria-label="Close" className="rounded-lg p-1 text-muted hover:bg-hover hover:text-ink"><X size={13} /></button>
          </div>
          <div className="grid grid-cols-5 gap-2">
            {Object.entries(presets).map(([name, hex]) => (
              <button
                key={name}
                disabled={busy}
                onClick={() => void save({ accent: name })}
                title={name}
                className={cn("relative grid h-9 place-items-center rounded-xl border transition hover:scale-105",
                  current.toLowerCase() === hex.toLowerCase() ? "border-ink" : "border-line")}
                style={{ background: hex }}
              >
                {current.toLowerCase() === hex.toLowerCase() && <Check size={14} className="text-black" />}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-xs text-muted">
            <input
              type="color"
              value={current}
              onChange={(e) => setA((x) => (x ? { ...x, accent: e.target.value } : x))}
              onBlur={(e) => void save({ accent: e.target.value })}
              className="h-8 w-10 cursor-pointer rounded-lg border border-line bg-transparent"
            />
            Any colour <span className="font-mono text-[10px]">{current}</span>
          </label>

          <div className="space-y-1.5 border-t border-line pt-3">
            <p className="tb-label">Sky dome location</p>
            <p className="text-[11px] text-muted">
              {a?.sky ? <>Set: <span className="font-mono">{a.sky.lat}, {a.sky.lon}</span></> : "A guess from your time zone."}
            </p>
            <div className="flex gap-2">
              <button onClick={locate} disabled={busy}
                className="flex items-center gap-1 rounded-lg border border-line bg-wash px-2.5 py-1 text-[11px] text-ink hover:border-accent/40">
                <LocateFixed size={11} /> Use my location
              </button>
              {a?.sky && (
                <button onClick={() => void save({ clear_sky: true }, "Back to the time-zone guess")} disabled={busy}
                  className="rounded-lg px-2.5 py-1 text-[11px] text-muted hover:text-ink">Clear</button>
              )}
            </div>
          </div>
          {note && <p className="text-[11px] text-muted">{note}</p>}
        </div>
      )}
    </div>
  );
}

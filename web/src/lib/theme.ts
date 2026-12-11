// Always dark. The accent colour (and where the sky dome is seen from) is chosen here on the PC, saved on the
// API (/v1/appearance) and followed by the phone. The last choice is cached so the page paints in it at once.
import { api } from "../api";

export interface Appearance {
  accent: string;
  on_accent: string;
  sky: { lat: number; lon: number } | null;
  presets?: Record<string, string>;
}

const CACHE = "tempus.appearance";
const SKY_KEY = "tempus.sky-location";

function cached(): Appearance | null {
  try { return JSON.parse(localStorage.getItem(CACHE) || "null") as Appearance | null; } catch { return null; }
}

export function applyAppearance(a: Appearance | null = cached()): void {
  const root = document.documentElement;
  root.dataset.theme = "dark";
  if (!a) return;
  root.style.setProperty("--color-accent", a.accent);
  root.style.setProperty("--color-on-accent", a.on_accent);
  root.style.setProperty("--color-accent-soft", `color-mix(in srgb, ${a.accent} 14%, #000)`);
  root.style.setProperty("--color-tier2", a.accent);
  try {
    localStorage.setItem(CACHE, JSON.stringify({ accent: a.accent, on_accent: a.on_accent, sky: a.sky }));
    if (a.sky) localStorage.setItem(SKY_KEY, JSON.stringify(a.sky));
  } catch { /* private mode: fine */ }
  window.dispatchEvent(new Event("tempus:sky"));
  window.dispatchEvent(new Event("tempus:appearance"));
}

export async function loadAppearance(): Promise<Appearance | null> {
  try {
    const a = await api<Appearance>("/appearance");
    applyAppearance(a);
    return a;
  } catch { return cached(); }
}

export async function saveAppearance(patch: { accent?: string; sky?: { lat: number; lon: number }; clear_sky?: boolean }): Promise<Appearance> {
  const a = await api<Appearance>("/appearance", { method: "PUT", json: patch });
  if (patch.clear_sky) { try { localStorage.removeItem(SKY_KEY); } catch { /* ignore */ } }
  applyAppearance(a);
  return a;
}

/** Kept for the app's boot call: dark, in the cached accent. */
export const applyTheme = () => applyAppearance();

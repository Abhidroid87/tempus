// Light / dark / system, remembered per browser. aw-webui ships the same three-way choice.
export type Theme = "light" | "dark" | "system";
const KEY = "tempus.theme";

export const getTheme = (): Theme => (localStorage.getItem(KEY) as Theme) || "system";

export function applyTheme(t: Theme = getTheme()): void {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function cycleTheme(): Theme {
  const next: Theme = ({ light: "dark", dark: "system", system: "light" } as const)[getTheme()];
  localStorage.setItem(KEY, next);
  applyTheme(next);
  return next;
}

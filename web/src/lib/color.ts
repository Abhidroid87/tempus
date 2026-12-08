// ActivityWatch's colouring (aw-webui util/color.ts, MPL-2.0): a small pastel scale picked by a
// hash of the name, so an app or category keeps its colour everywhere, plus a few fixed ones.
const SCALE = ["#90CAF9", "#FFE082", "#EF9A9A", "#A5D6A7", "#CE93D8", "#80CBC4", "#FFAB91", "#B0BEC5"];
const FIXED: Record<string, string> = {
  afk: "#EEE", "not-afk": "#7F6", uncategorized: "#CCC", firefox: "#F94", "google-chrome": "#6AA7FE",
  chromium: "#8CF", code: "#7CB9F2", spotify: "#5FA", essential: "#A5D6A7", useful: "#90CAF9", waste: "#EF9A9A",
};

function hash(str: string): number {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = ((h << 5) - h + str.charCodeAt(i)) | 0;
  return h;
}

export const colorFor = (name: string) => FIXED[name.toLowerCase()] ?? SCALE[Math.abs(hash(name)) % SCALE.length];

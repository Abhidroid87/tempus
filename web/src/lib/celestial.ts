// Sun & moon for the sky dome, the header chip and the dashboard wash.
// Positions use the standard low-precision formulas (as in suncalc, after Meeus): rise/set to a minute or
// two, plenty for drawing. Location: what "Use my location" saved, else a rough guess from the time zone
// (no prompt). The sky colour is interpolated from the sun's real altitude, so it never jumps.

export interface SkyLocation { lat: number; lon: number; label: string; exact: boolean }
export interface SkyPos { alt: number; az: number } // degrees; az from south, + towards west

export interface SunTimes {
  nightEnd: number; dawn: number; sunrise: number; goldenEnd: number; noon: number;
  goldenStart: number; sunset: number; dusk: number; night: number; // ms (NaN when the sun never crosses)
}

export interface CelestialState {
  hour: number;            // fractional local hour [0..24)
  sunriseHour: number;
  sunsetHour: number;
  solarNoonHour: number;
  sunAlt: number;          // -1 (lowest tonight) to +1 (today's noon height)
  moonAlt: number;         // same scale for the moon
  sunAltDeg: number;
  moonAltDeg: number;
  isDay: boolean;
  isTwilight: boolean;     // the sun between 10° below and 6° above the horizon
  lunarIllum: number;      // 0..1 lit fraction
  moonWaxing: boolean;
  moonPhaseName: string;
  phaseLabel: string;      // "Dawn", "Sunrise", "Morning Peak", "Solar Noon", "Afternoon", "Golden Hour", "Twilight", "Night"
  nextEvent: string;       // e.g. "Sunset in 4h 18m"
  times: SunTimes;
  location: SkyLocation;
  skyPalette: Palette;
}

export interface Palette { top: string; mid: string; horizon: string; orb: string; glow: string; washA: string; washB: string }

const RAD = Math.PI / 180;
const DAY_MS = 86_400_000;
const J1970 = 2440588;
const J2000 = 2451545;
const OBLIQ = RAD * 23.4397;
const J0 = 0.0009;

const toDays = (ms: number) => ms / DAY_MS - 0.5 + J1970 - J2000;
const fromJulian = (j: number) => (j + 0.5 - J1970) * DAY_MS;
const rightAsc = (l: number, b: number) => Math.atan2(Math.sin(l) * Math.cos(OBLIQ) - Math.tan(b) * Math.sin(OBLIQ), Math.cos(l));
const declin = (l: number, b: number) => Math.asin(Math.sin(b) * Math.cos(OBLIQ) + Math.cos(b) * Math.sin(OBLIQ) * Math.sin(l));
const sidereal = (d: number, lw: number) => RAD * (280.16 + 360.9856235 * d) - lw;
const altOf = (H: number, phi: number, dec: number) => Math.asin(Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(H));
const azOf = (H: number, phi: number, dec: number) => Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(phi) - Math.tan(dec) * Math.cos(phi));

function sunCoords(d: number) {
  const M = RAD * (357.5291 + 0.98560028 * d);
  const L = M + RAD * (1.9148 * Math.sin(M) + 0.02 * Math.sin(2 * M) + 0.0003 * Math.sin(3 * M)) + RAD * 102.9372 + Math.PI;
  return { M, L, ra: rightAsc(L, 0), dec: declin(L, 0) };
}

function moonCoords(d: number) {
  const L = RAD * (218.316 + 13.176396 * d);
  const M = RAD * (134.963 + 13.064993 * d);
  const F = RAD * (93.272 + 13.22935 * d);
  const l = L + RAD * 6.289 * Math.sin(M);
  const b = RAD * 5.128 * Math.sin(F);
  return { ra: rightAsc(l, b), dec: declin(l, b), dist: 385001 - 20905 * Math.cos(M) };
}

export function sunPosition(ms: number, loc: SkyLocation): SkyPos {
  const lw = RAD * -loc.lon, phi = RAD * loc.lat, d = toDays(ms);
  const c = sunCoords(d);
  const H = sidereal(d, lw) - c.ra;
  return { alt: altOf(H, phi, c.dec) / RAD, az: azOf(H, phi, c.dec) / RAD };
}

export function moonPosition(ms: number, loc: SkyLocation): SkyPos {
  const lw = RAD * -loc.lon, phi = RAD * loc.lat, d = toDays(ms);
  const c = moonCoords(d);
  const H = sidereal(d, lw) - c.ra;
  return { alt: altOf(H, phi, c.dec) / RAD, az: azOf(H, phi, c.dec) / RAD };
}

/** Lit fraction and phase (0 new → 0.5 full → 1 new) of the moon. */
export function moonPhase(ms: number): { fraction: number; phase: number } {
  const d = toDays(ms);
  const s = sunCoords(d), m = moonCoords(d);
  const sdist = 149598000;
  const phi = Math.acos(Math.sin(s.dec) * Math.sin(m.dec) + Math.cos(s.dec) * Math.cos(m.dec) * Math.cos(s.ra - m.ra));
  const inc = Math.atan2(sdist * Math.sin(phi), m.dist - sdist * Math.cos(phi));
  const angle = Math.atan2(
    Math.cos(s.dec) * Math.sin(s.ra - m.ra),
    Math.sin(s.dec) * Math.cos(m.dec) - Math.cos(s.dec) * Math.sin(m.dec) * Math.cos(s.ra - m.ra),
  );
  return { fraction: (1 + Math.cos(inc)) / 2, phase: 0.5 + (0.5 * inc * (angle < 0 ? -1 : 1)) / Math.PI };
}

export function moonPhaseName(phase: number): string {
  if (phase < 0.03 || phase > 0.97) return "New moon";
  if (phase < 0.22) return "Waxing crescent";
  if (phase < 0.28) return "First quarter";
  if (phase < 0.47) return "Waxing gibbous";
  if (phase < 0.53) return "Full moon";
  if (phase < 0.72) return "Waning gibbous";
  if (phase < 0.78) return "Last quarter";
  return "Waning crescent";
}

/** Sun event times for the local calendar day of `date`. */
export function sunTimes(date: Date, loc: SkyLocation): SunTimes {
  const noonLocal = new Date(date);
  noonLocal.setHours(12, 0, 0, 0);
  const lw = RAD * -loc.lon, phi = RAD * loc.lat, d = toDays(noonLocal.getTime());
  const n = Math.round(d - J0 - lw / (2 * Math.PI));
  const ds = J0 + lw / (2 * Math.PI) + n;
  const { M, L, dec } = sunCoords(ds);
  const transit = (a: number) => J2000 + a + 0.0053 * Math.sin(M) - 0.0069 * Math.sin(2 * L);
  const jNoon = transit(ds);
  const pair = (h: number): [number, number] => {
    const w = Math.acos((Math.sin(h * RAD) - Math.sin(phi) * Math.sin(dec)) / (Math.cos(phi) * Math.cos(dec)));
    const jSet = transit(J0 + (w + lw) / (2 * Math.PI) + n);
    return [fromJulian(jNoon - (jSet - jNoon)), fromJulian(jSet)];
  };
  const [sunrise, sunset] = pair(-0.833);
  const [dawn, dusk] = pair(-6);
  const [nightEnd, night] = pair(-18);
  const [goldenEnd, goldenStart] = pair(6);
  return { nightEnd, dawn, sunrise, goldenEnd, noon: fromJulian(jNoon), goldenStart, sunset, dusk, night };
}

// ---- where the sky is seen from ----

const LOC_KEY = "tempus.sky-location";
// A few common zones; anything else falls back to longitude from the UTC offset.
const TZ_GUESS: Record<string, [number, number, string]> = {
  "Asia/Kolkata": [21.1, 79.0, "India"], "Asia/Calcutta": [21.1, 79.0, "India"],
  "Asia/Dubai": [25.2, 55.3, "Dubai"], "Asia/Singapore": [1.35, 103.8, "Singapore"],
  "Asia/Tokyo": [35.7, 139.7, "Tokyo"], "Australia/Sydney": [-33.9, 151.2, "Sydney"],
  "Europe/London": [51.5, -0.1, "London"], "Europe/Berlin": [52.5, 13.4, "Berlin"], "Europe/Paris": [48.9, 2.35, "Paris"],
  "America/New_York": [40.7, -74.0, "New York"], "America/Chicago": [41.9, -87.6, "Chicago"],
  "America/Denver": [39.7, -105.0, "Denver"], "America/Los_Angeles": [34.05, -118.2, "Los Angeles"],
};

export function skyLocation(): SkyLocation {
  try {
    const raw = localStorage.getItem(LOC_KEY);
    if (raw) {
      const v = JSON.parse(raw) as { lat: number; lon: number };
      if (Number.isFinite(v.lat) && Number.isFinite(v.lon)) return { lat: v.lat, lon: v.lon, label: "your location", exact: true };
    }
  } catch { /* no storage: guess */ }
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const g = TZ_GUESS[tz];
  if (g) return { lat: g[0], lon: g[1], label: g[2], exact: false };
  return { lat: 30, lon: -new Date().getTimezoneOffset() / 4, label: tz || "your time zone", exact: false };
}

export function saveSkyLocation(lat: number, lon: number): void {
  try { localStorage.setItem(LOC_KEY, JSON.stringify({ lat: +lat.toFixed(2), lon: +lon.toFixed(2) })); } catch { /* ignore */ }
  window.dispatchEvent(new Event("tempus:sky"));
}

export function clearSkyLocation(): void {
  try { localStorage.removeItem(LOC_KEY); } catch { /* ignore */ }
  window.dispatchEvent(new Event("tempus:sky"));
}

// ---- sky colour from the sun's altitude ----

const STOPS: [number, Palette][] = [
  [-18, { top: "#020205", mid: "#05060f", horizon: "#0b0d1f", orb: "#e8edf5", glow: "#9e8cfc", washA: "#4daaff", washB: "#1a1440" }],
  [-10, { top: "#04050f", mid: "#0b0f2a", horizon: "#232a5c", orb: "#d6defa", glow: "#9e8cfc", washA: "#4daaff", washB: "#9e8cfc" }],
  [-4, { top: "#090a1c", mid: "#24183f", horizon: "#9a3e52", orb: "#ffa55c", glow: "#ff639c", washA: "#ff639c", washB: "#9e8cfc" }],
  [1, { top: "#0c1430", mid: "#3a2448", horizon: "#f16153", orb: "#ffa55c", glow: "#ffa55c", washA: "#ffa55c", washB: "#ff639c" }],
  [7, { top: "#0a1a36", mid: "#283a5e", horizon: "#e0915a", orb: "#ffef5c", glow: "#ffa55c", washA: "#ffef5c", washB: "#f16153" }],
  [20, { top: "#06182e", mid: "#0f3052", horizon: "#2f6f8f", orb: "#fff6a8", glow: "#8ae8ff", washA: "#8ae8ff", washB: "#93fdb5" }],
  [50, { top: "#041428", mid: "#0b2f55", horizon: "#2a7fa8", orb: "#fffbe0", glow: "#8ae8ff", washA: "#4daaff", washB: "#93fdb5" }],
];

const hex = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
export function mixHex(a: string, b: string, t: number): string {
  const x = hex(a), y = hex(b);
  return `#${x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, "0")).join("")}`;
}

export function skyPaletteAt(altDeg: number): Palette {
  if (altDeg <= STOPS[0][0]) return STOPS[0][1];
  for (let i = 1; i < STOPS.length; i++) {
    const [a1, p1] = STOPS[i - 1], [a2, p2] = STOPS[i];
    if (altDeg <= a2) {
      const t = (altDeg - a1) / (a2 - a1);
      const out = {} as Palette;
      (Object.keys(p1) as (keyof Palette)[]).forEach((k) => { out[k] = mixHex(p1[k], p2[k], t); });
      return out;
    }
  }
  return STOPS[STOPS.length - 1][1];
}

// ---- the summary everyone reads ----

function fmtDelta(ms: number): string {
  const totalMin = Math.max(1, Math.round(ms / 60_000));
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  return h > 0 ? `${h}h ${String(m).padStart(2, "0")}m` : `${m}m`;
}

const localHour = (ms: number, dayStart: number) => (ms - dayStart) / 3_600_000;
const finiteOr = (v: number, fallback: number) => (Number.isFinite(v) ? v : fallback);

/** Today's sunrise/sunset/noon as local hours (fixed 06:15/18:15 where the sun never crosses). */
export function solarBounds(d: Date, loc: SkyLocation = skyLocation()): { sunrise: number; sunset: number; noon: number } {
  const start = new Date(d); start.setHours(0, 0, 0, 0);
  const t = sunTimes(d, loc);
  return {
    sunrise: finiteOr(localHour(t.sunrise, start.getTime()), 6.25),
    sunset: finiteOr(localHour(t.sunset, start.getTime()), 18.25),
    noon: finiteOr(localHour(t.noon, start.getTime()), 12.25),
  };
}

export function moonIllumination(d: Date): number {
  return moonPhase(d.getTime()).fraction;
}

export function getCelestialState(d: Date = new Date(), loc: SkyLocation = skyLocation()): CelestialState {
  const ms = d.getTime();
  const start = new Date(d); start.setHours(0, 0, 0, 0);
  const hour = localHour(ms, start.getTime());
  const times = sunTimes(d, loc);
  const sun = sunPosition(ms, loc);
  const moon = moonPosition(ms, loc);
  const { fraction, phase } = moonPhase(ms);
  const noonAlt = Math.max(1, sunPosition(finiteOr(times.noon, ms), loc).alt);
  const lowAlt = Math.min(-1, sunPosition(finiteOr(times.noon, ms) - DAY_MS / 2, loc).alt);
  const norm = (a: number) => Math.max(-1, Math.min(1, a >= 0 ? a / noonAlt : a / -lowAlt));
  const bounds = solarBounds(d, loc);

  const morning = ms < finiteOr(times.noon, start.getTime() + DAY_MS / 2);
  let phaseLabel = "Night";
  if (sun.alt >= -10 && sun.alt < -0.833) phaseLabel = morning ? "Dawn" : "Twilight";
  else if (sun.alt >= -0.833 && sun.alt < 6) phaseLabel = morning ? "Sunrise" : "Golden Hour";
  else if (sun.alt >= 6) {
    if (Math.abs(ms - times.noon) <= 75 * 60_000) phaseLabel = "Solar Noon";
    else phaseLabel = morning ? "Morning Peak" : "Afternoon";
  }

  let nextEvent = "";
  if (Number.isFinite(times.sunrise) && ms < times.sunrise) nextEvent = `Sunrise in ${fmtDelta(times.sunrise - ms)}`;
  else if (Number.isFinite(times.goldenStart) && ms < times.goldenStart) nextEvent = `Sunset in ${fmtDelta(times.sunset - ms)}`;
  else if (Number.isFinite(times.sunset) && ms < times.sunset) nextEvent = `Golden hour · sunset in ${fmtDelta(times.sunset - ms)}`;
  else {
    const tomorrow = sunTimes(new Date(ms + DAY_MS), loc).sunrise;
    if (Number.isFinite(tomorrow)) nextEvent = `Sunrise in ${fmtDelta(tomorrow - ms)}`;
  }

  return {
    hour,
    sunriseHour: bounds.sunrise,
    sunsetHour: bounds.sunset,
    solarNoonHour: bounds.noon,
    sunAlt: norm(sun.alt),
    moonAlt: norm(moon.alt),
    sunAltDeg: sun.alt,
    moonAltDeg: moon.alt,
    isDay: sun.alt > -0.833,
    isTwilight: sun.alt > -10 && sun.alt < 6,
    lunarIllum: fraction,
    moonWaxing: phase < 0.5,
    moonPhaseName: moonPhaseName(phase),
    phaseLabel,
    nextEvent,
    times,
    location: loc,
    skyPalette: skyPaletteAt(sun.alt),
  };
}

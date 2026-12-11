import { LocateFixed } from "lucide-react";
import { useEffect, useId, useMemo, useState } from "react";
import type { Block } from "../api";
import { clock12, hm } from "../api";
import {
  getCelestialState, mixHex, moonPosition, skyLocation, sunPosition, sunTimes,
  type SkyLocation, type SkyPos,
} from "../lib/celestial";
import { STATUS, blockStatus } from "../lib/status";
import { saveAppearance } from "../lib/theme";
import { cn } from "./ui";

// The dome is the real sky, seen facing the equator (east on the left): height = altitude, sideways =
// azimuth. The outer ring is your day (sunrise → sunset, or sunset → sunrise at night) with your blocks.
const CX = 140;
const CY = 142;
const SKY_R = 104;
const PROJ_R = 96;
const RING_R = 118;
const HOUR = 3_600_000;
const DAY = 86_400_000;

function archPolar(r: number, frac: number) {
  const f = Math.max(0, Math.min(1, frac));
  const rad = Math.PI * (1 - f);
  return { x: CX + r * Math.cos(rad), y: CY - r * Math.sin(rad) };
}

function semiArcPath(r: number, f1: number, f2: number): string {
  const p1 = archPolar(r, f1);
  const p2 = archPolar(r, f2);
  return `M ${p1.x.toFixed(2)} ${p1.y.toFixed(2)} A ${r} ${r} 0 0 1 ${p2.x.toFixed(2)} ${p2.y.toFixed(2)}`;
}

function skyPoint(p: SkyPos, facingSouth: boolean) {
  const alt = (p.alt * Math.PI) / 180, az = (p.az * Math.PI) / 180;
  return {
    x: CX + PROJ_R * Math.cos(alt) * Math.sin(az) * (facingSouth ? 1 : -1),
    y: CY - PROJ_R * Math.sin(alt),
  };
}

/** Above-horizon runs of a body's track as SVG paths. */
function trackPaths(pos: (ms: number) => SkyPos, from: number, to: number, facingSouth: boolean, step = 8 * 60_000) {
  const runs: string[] = [];
  let cur: string[] = [];
  for (let t = from; t <= to; t += step) {
    const p = pos(t);
    if (p.alt > -0.5) {
      const q = skyPoint(p, facingSouth);
      cur.push(`${cur.length ? "L" : "M"} ${q.x.toFixed(1)} ${q.y.toFixed(1)}`);
    } else if (cur.length) { runs.push(cur.join(" ")); cur = []; }
  }
  if (cur.length) runs.push(cur.join(" "));
  return runs.filter((r) => r.includes("L"));
}

/** The lit part of a moon disc of radius r; k = lit fraction, lit on the right when litRight. */
function moonLitPath(r: number, k: number, litRight: boolean) {
  const rx = r * Math.abs(1 - 2 * k);
  const limb = litRight ? 1 : 0;
  const term = (k < 0.5) === litRight ? 0 : 1;
  return `M 0 ${-r} A ${r} ${r} 0 0 ${limb} 0 ${r} A ${rx.toFixed(2)} ${r} 0 0 ${term} 0 ${-r} Z`;
}

const clock = (ms: number) => {
  if (!Number.isFinite(ms)) return "--:--";
  return clock12(new Date(ms));
};
const span = (ms: number) => `${Math.floor(ms / HOUR)}h ${String(Math.round((ms % HOUR) / 60_000)).padStart(2, "0")}m`;
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

// Seeded so the stars stay put between renders.
const STARS = (() => {
  let s = 7;
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647);
  return Array.from({ length: 46 }, () => {
    const a = Math.PI * (0.06 + rnd() * 0.88), r = SKY_R * Math.sqrt(0.12 + rnd() * 0.86);
    return { x: CX + r * Math.cos(a), y: CY - 12 - r * Math.sin(a) * 0.95, r: 0.35 + rnd() * 1.05, k: Math.floor(rnd() * 3) };
  }).filter((p) => p.y < CY - 14);
})();

export function CelestialClockDial({
  blocks, currentBlock, className,
}: {
  blocks: Block[];
  currentBlock: Block | null;
  className?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const [now, setNow] = useState(() => new Date());
  const [loc, setLoc] = useState<SkyLocation>(() => skyLocation());
  const [locating, setLocating] = useState(false);

  useEffect(() => {
    const id = setInterval(() => { setNow(new Date()); }, 15_000);
    const onSky = () => { setLoc(skyLocation()); };
    window.addEventListener("tempus:sky", onSky);
    return () => { clearInterval(id); window.removeEventListener("tempus:sky", onSky); };
  }, []);

  const ms = now.getTime();
  const cel = useMemo(() => getCelestialState(now, loc), [now, loc]);
  const facingSouth = loc.lat >= 0;
  const dayKey = new Date(now).setHours(0, 0, 0, 0);

  const { today, yesterday, tomorrow } = useMemo(() => ({
    today: sunTimes(new Date(dayKey), loc),
    yesterday: sunTimes(new Date(dayKey - DAY), loc),
    tomorrow: sunTimes(new Date(dayKey + DAY), loc),
  }), [dayKey, loc]);

  // The ring's window: today's daylight, or the night we're in (fixed 06:15/18:15 near the poles).
  const fallbackRise = dayKey + 6.25 * HOUR, fallbackSet = dayKey + 18.25 * HOUR;
  const rise = Number.isFinite(today.sunrise) ? today.sunrise : fallbackRise;
  const set = Number.isFinite(today.sunset) ? today.sunset : fallbackSet;
  const isDayWin = ms >= rise && ms <= set;
  const [winStart, winEnd] = isDayWin
    ? [rise, set]
    : ms < rise
      ? [Number.isFinite(yesterday.sunset) ? yesterday.sunset : fallbackSet - DAY, rise]
      : [set, Number.isFinite(tomorrow.sunrise) ? tomorrow.sunrise : fallbackRise + DAY];
  const frac = (t: number) => (t - winStart) / (winEnd - winStart);
  const nowFrac = clamp01(frac(ms));

  const arcBlocks = useMemo(() => blocks
    .filter((b) => b.kind !== "routine" && b.status !== "superseded")
    .map((b) => ({ b, f1: clamp01(frac(new Date(b.start_at).getTime())), f2: clamp01(frac(new Date(b.end_at).getTime())) }))
    .filter((x) => x.f2 > x.f1),
  [blocks, winStart, winEnd]); // eslint-disable-line react-hooks/exhaustive-deps

  // Light bands on the ring: golden hours by day, blue hours by night.
  const bands = isDayWin
    ? [[today.sunrise, today.goldenEnd], [today.goldenStart, today.sunset]].map(([a, b]) => ({ a, b, c: "#ffa55c" }))
    : [
        { a: winStart, b: ms < rise ? yesterday.dusk : today.dusk, c: "#ff639c" },
        { a: ms < rise ? today.dawn : tomorrow.dawn, b: winEnd, c: "#9e8cfc" },
      ];
  const hourTicks: number[] = [];
  for (let t = Math.ceil(winStart / HOUR) * HOUR; t < winEnd; t += HOUR) hourTicks.push(frac(t));

  // Bodies
  const sun = sunPosition(ms, loc);
  const moon = moonPosition(ms, loc);
  const sunPt = skyPoint(sun, facingSouth);
  const moonPt = skyPoint(moon, facingSouth);
  const sunUp = sun.alt > -0.833;
  const moonUp = moon.alt > -0.5;
  const sunTrack = useMemo(
    () => trackPaths((t) => sunPosition(t, loc), dayKey, dayKey + DAY, facingSouth),
    [dayKey, loc, facingSouth],
  );
  const sunDone = useMemo(
    () => trackPaths((t) => sunPosition(t, loc), dayKey, ms, facingSouth),
    [dayKey, loc, facingSouth, Math.floor(ms / 300_000)], // eslint-disable-line react-hooks/exhaustive-deps
  );
  const moonTrack = useMemo(
    () => trackPaths((t) => moonPosition(t, loc), ms - 9 * HOUR, ms + 9 * HOUR, facingSouth, 12 * 60_000),
    [loc, facingSouth, Math.floor(ms / 600_000)], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const pal = cel.skyPalette;
  const darkness = clamp01((-sun.alt - 2) / 12) * (moonUp ? 1 - 0.35 * cel.lunarIllum : 1);
  const horizonGlow = clamp01(1 - Math.abs(sun.alt - 1) / 12);
  const lowSun = clamp01(1 - sun.alt / 20);
  const sunCore = mixHex("#fffbe0", "#ff8a3d", lowSun);
  const sunHalo = mixHex("#ffef5c", "#f16153", lowSun);
  const cloudFill = sun.alt > 12 ? "#ffffff" : sun.alt > -4 ? mixHex("#ffa55c", "#ff639c", clamp01((6 - sun.alt) / 10)) : "#8b93b8";
  const cloudOpacity = sun.alt > 12 ? 0.22 : sun.alt > -4 ? 0.32 : 0.12;
  const litRight = cel.moonWaxing === facingSouth;
  const isSleepy = (!cel.isDay && !cel.isTwilight) || currentBlock?.status === "paused";
  const timeLabel = clock12(now);
  const glide = { transition: "transform 15s linear" };

  const thought = useMemo(() => {
    if (currentBlock?.status === "paused") return "Paused · catch your breath";
    const h = cel.hour;
    if (cel.phaseLabel === "Night") return h < 12 ? "Deep night · rest & recharge" : h < 22 ? "Evening · wind down gently" : "Late night · prepare for sleep";
    if (cel.phaseLabel === "Dawn") return "Pre-dawn · quiet threshold";
    if (cel.phaseLabel === "Sunrise") return "Morning rise · fresh mind";
    if (cel.phaseLabel === "Morning Peak") return "Morning peak · deep work window";
    if (cel.phaseLabel === "Solar Noon") return "High sun · peak momentum";
    if (cel.phaseLabel === "Afternoon") return "Afternoon · steady flow";
    if (cel.phaseLabel === "Golden Hour") return "Golden hour · wrap up key work";
    return "Twilight · close the loops";
  }, [cel.hour, cel.phaseLabel, currentBlock?.status]);

  const useMyLocation = () => {
    if (!("geolocation" in navigator)) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { void saveAppearance({ sky: { lat: p.coords.latitude, lon: p.coords.longitude } }).finally(() => setLocating(false)); },
      () => { setLocating(false); },
      { maximumAge: DAY, timeout: 10_000 },
    );
  };

  const noonAlt = Number.isFinite(today.noon) ? Math.round(sunPosition(today.noon, loc).alt) : null;
  const daylight = Number.isFinite(today.sunrise) && Number.isFinite(today.sunset) ? today.sunset - today.sunrise : null;

  return (
    <div
      className={cn(
        "relative flex flex-col items-center justify-between overflow-hidden rounded-2xl border border-white/10 bg-black/40 p-3.5 backdrop-blur-md",
        className,
      )}
    >
      <div className="w-full max-w-[280px]">
        <svg viewBox="0 0 280 176" className="h-auto w-full overflow-visible select-none" role="img"
          aria-label={`${cel.phaseLabel}. Sun ${Math.round(sun.alt)}° ${sun.alt >= 0 ? "above" : "below"} the horizon. ${cel.moonPhaseName}.`}>
          <defs>
            <clipPath id={`${uid}-dome`}>
              <path d={`M ${CX - SKY_R} ${CY} A ${SKY_R} ${SKY_R} 0 0 1 ${CX + SKY_R} ${CY} Z`} />
            </clipPath>
            <linearGradient id={`${uid}-sky`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={pal.top} />
              <stop offset="58%" stopColor={pal.mid} />
              <stop offset="100%" stopColor={pal.horizon} />
            </linearGradient>
            <radialGradient id={`${uid}-hglow`} cx="50%" cy="100%" r="100%">
              <stop offset="0%" stopColor={pal.glow} stopOpacity="0.85" />
              <stop offset="45%" stopColor={pal.glow} stopOpacity="0.22" />
              <stop offset="100%" stopColor={pal.glow} stopOpacity="0" />
            </radialGradient>
            <radialGradient id={`${uid}-sun`} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#ffffff" stopOpacity="1" />
              <stop offset="30%" stopColor={sunHalo} stopOpacity="0.85" />
              <stop offset="68%" stopColor={sunHalo} stopOpacity="0.22" />
              <stop offset="100%" stopColor={sunHalo} stopOpacity="0" />
            </radialGradient>
            <radialGradient id={`${uid}-moon`} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#f1f5f9" stopOpacity="0.7" />
              <stop offset="45%" stopColor="#9e8cfc" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#9e8cfc" stopOpacity="0" />
            </radialGradient>
            <clipPath id={`${uid}-lit`}>
              <path d={moonLitPath(6.8, cel.lunarIllum, litRight)} />
            </clipPath>
          </defs>

          {/* Outer ring: the current half of your day */}
          <path d={semiArcPath(RING_R, 0, 1)} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="4.5" strokeLinecap="round" />
          {bands.filter((x) => Number.isFinite(x.a) && Number.isFinite(x.b)).map((x, i) => (
            <path key={i} d={semiArcPath(RING_R, clamp01(frac(x.a)), clamp01(frac(x.b)))} fill="none"
              stroke={x.c} strokeOpacity="0.32" strokeWidth="4.5" />
          ))}
          <path d={semiArcPath(RING_R, 0, nowFrac)} fill="none" stroke={pal.orb} strokeWidth="4.5" strokeLinecap="round" opacity="0.3" />
          {hourTicks.map((f, i) => {
            const a = archPolar(RING_R + 5, f), b = archPolar(RING_R + 8.5, f);
            return <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="rgba(255,255,255,0.28)" strokeWidth="0.8" />;
          })}
          {arcBlocks.map(({ b, f1, f2 }) => {
            const st = blockStatus(b, now);
            return (
              <path key={b.id} d={semiArcPath(RING_R, f1, f2)} fill="none" stroke={STATUS[st].color}
                strokeWidth="5" strokeLinecap="round" opacity={b.status === "done" ? 0.45 : 0.95}>
                <title>{`${b.title} (${hm(b.start_at)}–${hm(b.end_at)})`}</title>
              </path>
            );
          })}

          {/* The sky */}
          <g clipPath={`url(#${uid}-dome)`}>
            <rect x={CX - SKY_R} y={CY - SKY_R} width={SKY_R * 2} height={SKY_R} fill={`url(#${uid}-sky)`} style={{ transition: "fill 2s" }} />
            {/* Horizon glow sits where the sun is, even below the horizon */}
            <ellipse cx={Math.max(CX - SKY_R, Math.min(CX + SKY_R, sunPt.x))} cy={CY} rx="96" ry="46"
              fill={`url(#${uid}-hglow)`} opacity={horizonGlow} />

            {darkness > 0.02 && (
              <g opacity={darkness}>
                {STARS.map((s, i) => (
                  <circle key={i} cx={s.x} cy={s.y} r={s.r} fill="#eef2ff" className={`cel-star-${s.k + 1}`} />
                ))}
                {darkness > 0.6 && <line x1="0" y1="0" x2="16" y2="6" stroke="#fff" strokeWidth="0.9" strokeLinecap="round" className="cel-meteor" />}
              </g>
            )}

            {/* Tracks: today's sun, the moon's next hours */}
            {sunTrack.map((d, i) => (
              <path key={`st${i}`} d={d} fill="none" stroke={pal.orb} strokeOpacity="0.28" strokeDasharray="2 3.5" strokeWidth="1" />
            ))}
            {sunDone.map((d, i) => (
              <path key={`sd${i}`} d={d} fill="none" stroke={pal.orb} strokeOpacity="0.55" strokeWidth="1.2" strokeLinecap="round" />
            ))}
            {moonUp && moonTrack.map((d, i) => (
              <path key={`mt${i}`} d={d} fill="none" stroke="#c9d2f5" strokeOpacity="0.18" strokeDasharray="1 3" strokeWidth="1" />
            ))}

            {/* Clouds drift across, tinted by the light */}
            <g fill={cloudFill} opacity={cloudOpacity} style={{ transition: "opacity 2s" }}>
              <g className="cel-drift-a">
                <ellipse cx="92" cy="80" rx="20" ry="5.5" /><ellipse cx="103" cy="76.5" rx="12" ry="5" /><ellipse cx="84" cy="78" rx="8" ry="4" />
              </g>
              <g className="cel-drift-b">
                <ellipse cx="186" cy="96" rx="17" ry="4.5" /><ellipse cx="195" cy="93" rx="9" ry="4" />
              </g>
            </g>

            {/* Moon: real phase shape, pale when it's up in daylight */}
            {moonUp && (
              <g style={{ transform: `translate(${moonPt.x}px, ${moonPt.y}px)`, ...glide }} opacity={sunUp ? 0.6 : 1}>
                <title>{`${cel.moonPhaseName} · ${Math.round(cel.lunarIllum * 100)}% lit · ${Math.round(moon.alt)}° up`}</title>
                {!sunUp && <circle r={12 + 10 * cel.lunarIllum} fill={`url(#${uid}-moon)`} className="cel-breathe" />}
                <circle r="6.8" fill="#1b2140" opacity="0.85" />
                <path d={moonLitPath(6.8, cel.lunarIllum, litRight)} fill="#eef1f8" />
                <g clipPath={`url(#${uid}-lit)`} fill="#9aa3bf" opacity="0.35">
                  <circle cx="-2" cy="-2.2" r="1.4" /><circle cx="2.4" cy="1.6" r="1.1" /><circle cx="-0.8" cy="3.2" r="0.8" /><circle cx="3" cy="-2.8" r="0.7" />
                </g>
              </g>
            )}

            {/* Sun: warmer and bigger near the horizon */}
            {sun.alt > -3 && (
              <g style={{ transform: `translate(${sunPt.x}px, ${sunPt.y}px)`, ...glide }}>
                <title>{`Sun ${Math.round(sun.alt)}° ${sun.alt >= 0 ? "up" : "below"}`}</title>
                <circle r={18 + lowSun * 10} fill={`url(#${uid}-sun)`} className="cel-breathe" />
                {sun.alt > 4 && (
                  <g className="cel-spin" stroke={sunHalo} strokeWidth="1.2" strokeLinecap="round" opacity="0.8">
                    {Array.from({ length: 12 }, (_, i) => {
                      const a = (i * Math.PI) / 6, r1 = 10.5, r2 = i % 2 ? 13 : 15.5;
                      return <line key={i} x1={r1 * Math.cos(a)} y1={r1 * Math.sin(a)} x2={r2 * Math.cos(a)} y2={r2 * Math.sin(a)} />;
                    })}
                  </g>
                )}
                <circle r="7" fill={sunCore} />
              </g>
            )}

            {/* Sleepy cloud at night or while paused */}
            {isSleepy && (
              <g transform="translate(206, 70)">
                <path d="M-16 5 C-24 5 -26 -2 -19 -7 C-22 -15 -11 -20 -4 -14 C2 -20 13 -17 15 -9 C22 -9 25 0 18 5 Z" fill="#94a3b8" opacity="0.2" />
                <text x="12" y="-9" fontSize="9" fontWeight="bold" fill="#8ae8ff" className="cel-zzz-1">Z</text>
                <text x="19" y="-18" fontSize="11" fontWeight="bold" fill="#9e8cfc" className="cel-zzz-2">z</text>
              </g>
            )}

            {/* Hills: the sun and moon set behind them */}
            <path d="M 30 142 L 30 133 Q 58 123 90 130 T 150 127 T 208 129 T 252 132 L 252 142 Z"
              fill={mixHex(pal.horizon, "#000000", 0.72)} stroke={pal.glow} strokeOpacity={0.35 * horizonGlow} strokeWidth="0.8" />
            <path d="M 30 142 L 30 137 Q 72 130 112 136 T 182 134 T 252 136 L 252 142 Z" fill={mixHex(pal.horizon, "#000000", 0.88)} />
            {!cel.isDay && [[70, 137.5], [77, 138.5], [150, 136.5], [156, 137.2], [213, 137.6]].map(([x, y], i) => (
              <circle key={i} cx={x} cy={y} r="0.7" fill="#ffef5c" opacity="0.75" className={`cel-star-${(i % 3) + 1}`} />
            ))}
          </g>

          <path d={semiArcPath(SKY_R, 0, 1)} fill="none" stroke="rgba(255,255,255,0.14)" strokeWidth="1" />
          <line x1={CX - RING_R - 6} y1={CY} x2={CX + RING_R + 6} y2={CY} stroke="rgba(255,255,255,0.22)" strokeWidth="1.2" />

          <g fontSize="8.5" fontFamily="var(--font-mono)" textAnchor="middle">
            <text x={CX - SKY_R} y={CY + 14} fill="rgba(255,255,255,0.55)">{isDayWin ? `RISE ${clock(winStart)}` : `SET ${clock(winStart)}`}</text>
            <text x={CX} y={CY + 14} fill="rgba(255,255,255,0.42)">
              {isDayWin ? `NOON ${clock(today.noon)}` : cel.moonPhaseName.toUpperCase()}
            </text>
            <text x={CX + SKY_R} y={CY + 14} fill="rgba(255,255,255,0.55)">{isDayWin ? `SET ${clock(winEnd)}` : `RISE ${clock(winEnd)}`}</text>
          </g>

          {/* Where we are in this half of the day */}
          <g style={{ transform: `translate(${archPolar(RING_R, nowFrac).x}px, ${archPolar(RING_R, nowFrac).y}px)`, ...glide }}>
            <circle r="7" fill={pal.orb} opacity="0.3" className="cel-ping" />
            <circle r="4" fill={pal.orb} stroke="#000" strokeWidth="1.2" />
          </g>

          <g textAnchor="middle">
            <text x={CX} y={CY - 30} fill="#ffffff" fontSize="22" fontWeight="600" fontFamily="var(--font-mono)" letterSpacing="-0.5"
              style={{ paintOrder: "stroke", stroke: "rgba(0,0,0,0.45)", strokeWidth: 3 }}>
              {timeLabel}
            </text>
            <text x={CX} y={CY - 17} fill={pal.orb} fontSize="8.5" fontWeight="600" letterSpacing="1.4" fontFamily="var(--font-mono)">
              {cel.phaseLabel.toUpperCase()} · {Math.round(sun.alt)}°
            </text>
          </g>
        </svg>
      </div>

      <div className="mt-1 w-full space-y-1.5 rounded-xl border border-white/10 bg-black/30 px-3 py-2 text-center">
        <p className="truncate text-[11px] font-medium text-ink">{thought}</p>
        <p className="text-[10px] text-muted">{cel.nextEvent}</p>
        <div className="flex flex-wrap items-center justify-center gap-x-2.5 gap-y-0.5 border-t border-white/5 pt-1.5 font-mono text-[9.5px] tabular-nums text-muted">
          {daylight !== null && <span title="Daylight today">☀ {span(daylight)}</span>}
          {noonAlt !== null && <span title="Highest the sun gets today">▲ {noonAlt}°</span>}
          <span title={cel.moonPhaseName}>☾ {Math.round(cel.lunarIllum * 100)}%</span>
          {loc.exact ? (
            <span title={`${loc.lat}, ${loc.lon}`}>⌖ here</span>
          ) : (
            <button onClick={useMyLocation} disabled={locating}
              title={`Times are a guess for ${loc.label}. Use this device's location for exact sunrise and sunset.`}
              className="inline-flex items-center gap-1 text-accent/90 hover:text-accent disabled:opacity-50">
              <LocateFixed size={9} /> {locating ? "locating…" : `≈ ${loc.label}`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

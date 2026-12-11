package app.tempus.ui

import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.tan

/**
 * Sun & moon for the Home sky dome: the same low-precision formulas as the PC (web/src/lib/celestial.ts,
 * as in suncalc, after Meeus). Location: the PC's saved one when synced, else a guess from the time zone.
 */
data class SkyLocation(val lat: Double, val lon: Double, val label: String, val exact: Boolean)
data class SkyPos(val alt: Double, val az: Double) // degrees; az from south, + towards west
data class SunTimes(
    val dawn: Double, val sunrise: Double, val goldenEnd: Double, val noon: Double,
    val goldenStart: Double, val sunset: Double, val dusk: Double, // epoch ms (NaN when the sun never crosses)
)
data class Palette(val top: Long, val mid: Long, val horizon: Long, val orb: Long, val glow: Long)

object Celestial {
    private const val RAD = PI / 180
    private const val DAY_MS = 86_400_000.0
    private const val J1970 = 2440588.0
    private const val J2000 = 2451545.0
    private const val J0 = 0.0009
    private val OBLIQ = RAD * 23.4397

    private fun toDays(ms: Double) = ms / DAY_MS - 0.5 + J1970 - J2000
    private fun fromJulian(j: Double) = (j + 0.5 - J1970) * DAY_MS
    private fun rightAsc(l: Double, b: Double) = atan2(sin(l) * cos(OBLIQ) - tan(b) * sin(OBLIQ), cos(l))
    private fun declin(l: Double, b: Double) = asin(sin(b) * cos(OBLIQ) + cos(b) * sin(OBLIQ) * sin(l))
    private fun sidereal(d: Double, lw: Double) = RAD * (280.16 + 360.9856235 * d) - lw
    private fun altOf(h: Double, phi: Double, dec: Double) = asin(sin(phi) * sin(dec) + cos(phi) * cos(dec) * cos(h))
    private fun azOf(h: Double, phi: Double, dec: Double) = atan2(sin(h), cos(h) * sin(phi) - tan(dec) * cos(phi))

    private class Coords(val m: Double, val l: Double, val ra: Double, val dec: Double, val dist: Double = 0.0)

    private fun sunCoords(d: Double): Coords {
        val m = RAD * (357.5291 + 0.98560028 * d)
        val l = m + RAD * (1.9148 * sin(m) + 0.02 * sin(2 * m) + 0.0003 * sin(3 * m)) + RAD * 102.9372 + PI
        return Coords(m, l, rightAsc(l, 0.0), declin(l, 0.0))
    }

    private fun moonCoords(d: Double): Coords {
        val lm = RAD * (218.316 + 13.176396 * d)
        val m = RAD * (134.963 + 13.064993 * d)
        val f = RAD * (93.272 + 13.22935 * d)
        val l = lm + RAD * 6.289 * sin(m)
        val b = RAD * 5.128 * sin(f)
        return Coords(m, l, rightAsc(l, b), declin(l, b), 385001 - 20905 * cos(m))
    }

    fun sunPosition(ms: Long, loc: SkyLocation): SkyPos {
        val lw = RAD * -loc.lon; val phi = RAD * loc.lat; val d = toDays(ms.toDouble())
        val c = sunCoords(d); val h = sidereal(d, lw) - c.ra
        return SkyPos(altOf(h, phi, c.dec) / RAD, azOf(h, phi, c.dec) / RAD)
    }

    fun moonPosition(ms: Long, loc: SkyLocation): SkyPos {
        val lw = RAD * -loc.lon; val phi = RAD * loc.lat; val d = toDays(ms.toDouble())
        val c = moonCoords(d); val h = sidereal(d, lw) - c.ra
        return SkyPos(altOf(h, phi, c.dec) / RAD, azOf(h, phi, c.dec) / RAD)
    }

    /** Lit fraction and phase (0 new → 0.5 full → 1 new). */
    fun moonPhase(ms: Long): Pair<Double, Double> {
        val d = toDays(ms.toDouble())
        val s = sunCoords(d); val m = moonCoords(d)
        val sdist = 149598000.0
        val phi = acos(sin(s.dec) * sin(m.dec) + cos(s.dec) * cos(m.dec) * cos(s.ra - m.ra))
        val inc = atan2(sdist * sin(phi), m.dist - sdist * cos(phi))
        val angle = atan2(cos(s.dec) * sin(s.ra - m.ra), sin(s.dec) * cos(m.dec) - cos(s.dec) * sin(m.dec) * cos(s.ra - m.ra))
        return (1 + cos(inc)) / 2 to 0.5 + 0.5 * inc * (if (angle < 0) -1 else 1) / PI
    }

    fun moonPhaseName(phase: Double): String = when {
        phase < 0.03 || phase > 0.97 -> "New moon"
        phase < 0.22 -> "Waxing crescent"
        phase < 0.28 -> "First quarter"
        phase < 0.47 -> "Waxing gibbous"
        phase < 0.53 -> "Full moon"
        phase < 0.72 -> "Waning gibbous"
        phase < 0.78 -> "Last quarter"
        else -> "Waning crescent"
    }

    /** Sun events for the local calendar day containing `dayMs`. */
    fun sunTimes(dayMs: Long, loc: SkyLocation, zone: ZoneId = ZoneId.systemDefault()): SunTimes {
        val noonLocal = Instant.ofEpochMilli(dayMs).atZone(zone).toLocalDate().atTime(LocalTime.NOON).atZone(zone).toInstant().toEpochMilli()
        val lw = RAD * -loc.lon; val phi = RAD * loc.lat; val d = toDays(noonLocal.toDouble())
        val n = Math.round(d - J0 - lw / (2 * PI)).toDouble()
        val ds = J0 + lw / (2 * PI) + n
        val c = sunCoords(ds)
        fun transit(a: Double) = J2000 + a + 0.0053 * sin(c.m) - 0.0069 * sin(2 * c.l)
        val jNoon = transit(ds)
        fun pair(h: Double): Pair<Double, Double> {
            val w = acos((sin(h * RAD) - sin(phi) * sin(c.dec)) / (cos(phi) * cos(c.dec)))
            val jSet = transit(J0 + (w + lw) / (2 * PI) + n)
            return fromJulian(jNoon - (jSet - jNoon)) to fromJulian(jSet)
        }
        val (rise, set) = pair(-0.833)
        val (dawn, dusk) = pair(-6.0)
        val (gEnd, gStart) = pair(6.0)
        return SunTimes(dawn, rise, gEnd, fromJulian(jNoon), gStart, set, dusk)
    }

    // ---- sky colour from the sun's altitude (same stops as the PC) ----
    private val STOPS: List<Pair<Double, Palette>> = listOf(
        -18.0 to Palette(0xFF020205, 0xFF05060F, 0xFF0B0D1F, 0xFFE8EDF5, 0xFF9E8CFC),
        -10.0 to Palette(0xFF04050F, 0xFF0B0F2A, 0xFF232A5C, 0xFFD6DEFA, 0xFF9E8CFC),
        -4.0 to Palette(0xFF090A1C, 0xFF24183F, 0xFF9A3E52, 0xFFFFA55C, 0xFFFF639C),
        1.0 to Palette(0xFF0C1430, 0xFF3A2448, 0xFFF16153, 0xFFFFA55C, 0xFFFFA55C),
        7.0 to Palette(0xFF0A1A36, 0xFF283A5E, 0xFFE0915A, 0xFFFFEF5C, 0xFFFFA55C),
        20.0 to Palette(0xFF06182E, 0xFF0F3052, 0xFF2F6F8F, 0xFFFFF6A8, 0xFF8AE8FF),
        50.0 to Palette(0xFF041428, 0xFF0B2F55, 0xFF2A7FA8, 0xFFFFFBE0, 0xFF8AE8FF),
    )

    fun mix(a: Long, b: Long, t: Double): Long {
        fun ch(c: Long, s: Int) = ((c shr s) and 0xFF).toDouble()
        fun m(s: Int) = (ch(a, s) + (ch(b, s) - ch(a, s)) * t.coerceIn(0.0, 1.0)).roundToInt().toLong()
        return 0xFF000000 or (m(16) shl 16) or (m(8) shl 8) or m(0)
    }

    fun paletteAt(alt: Double): Palette {
        if (alt <= STOPS.first().first) return STOPS.first().second
        for (i in 1 until STOPS.size) {
            val (a1, p1) = STOPS[i - 1]; val (a2, p2) = STOPS[i]
            if (alt <= a2) {
                val t = (alt - a1) / (a2 - a1)
                return Palette(mix(p1.top, p2.top, t), mix(p1.mid, p2.mid, t), mix(p1.horizon, p2.horizon, t),
                    mix(p1.orb, p2.orb, t), mix(p1.glow, p2.glow, t))
            }
        }
        return STOPS.last().second
    }

    fun phaseLabel(alt: Double, ms: Long, times: SunTimes): String {
        val morning = if (times.noon.isNaN()) ZonedDateTime.now().hour < 12 else ms < times.noon
        return when {
            alt < -10 -> "Night"
            alt < -0.833 -> if (morning) "Dawn" else "Twilight"
            alt < 6 -> if (morning) "Sunrise" else "Golden hour"
            !times.noon.isNaN() && abs(ms - times.noon) <= 75 * 60_000 -> "Solar noon"
            morning -> "Morning peak"
            else -> "Afternoon"
        }
    }

    // ---- where the sky is seen from ----
    private val TZ_GUESS = mapOf(
        "Asia/Kolkata" to Triple(21.1, 79.0, "India"), "Asia/Calcutta" to Triple(21.1, 79.0, "India"),
        "Asia/Dubai" to Triple(25.2, 55.3, "Dubai"), "Asia/Singapore" to Triple(1.35, 103.8, "Singapore"),
        "Asia/Tokyo" to Triple(35.7, 139.7, "Tokyo"), "Australia/Sydney" to Triple(-33.9, 151.2, "Sydney"),
        "Europe/London" to Triple(51.5, -0.1, "London"), "Europe/Berlin" to Triple(52.5, 13.4, "Berlin"),
        "Europe/Paris" to Triple(48.9, 2.35, "Paris"), "America/New_York" to Triple(40.7, -74.0, "New York"),
        "America/Chicago" to Triple(41.9, -87.6, "Chicago"), "America/Denver" to Triple(39.7, -105.0, "Denver"),
        "America/Los_Angeles" to Triple(34.05, -118.2, "Los Angeles"),
    )

    fun skyLocation(pcLat: Double?, pcLon: Double?): SkyLocation {
        if (pcLat != null && pcLon != null) return SkyLocation(pcLat, pcLon, "your location", true)
        val zone = ZoneId.systemDefault()
        TZ_GUESS[zone.id]?.let { (lat, lon, label) -> return SkyLocation(lat, lon, label, false) }
        val offsetH = zone.rules.getOffset(Instant.now()).totalSeconds / 3600.0
        return SkyLocation(30.0, offsetH * 15, zone.id, false)
    }
}

/** Top-level shortcut (the PC's coordinates when it has them, else a time-zone guess). */
fun skyLocation(pcLat: Double?, pcLon: Double?): SkyLocation = Celestial.skyLocation(pcLat, pcLon)

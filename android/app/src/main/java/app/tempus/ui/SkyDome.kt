package app.tempus.ui

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.tempus.data.RBlock
import app.tempus.data.ms
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.random.Random

private const val HOUR = 3_600_000L
private const val DAY = 86_400_000L
private val CLOCK = DateTimeFormatter.ofPattern("h:mm a").withZone(ZoneId.systemDefault())

private fun c(v: Long) = Color(v)
private fun Double.f() = toFloat()

/**
 * The real sky, as on the PC dashboard: seen facing the equator (east on the left), height = altitude,
 * sideways = azimuth. The outer ring is the current half of your day (sunrise → sunset, or sunset →
 * sunrise at night) with your blocks in their status colours; golden/blue hours are tinted bands.
 */
@Composable
fun SkyDome(blocks: List<RBlock>, now: Long, lat: Double? = null, lon: Double? = null, modifier: Modifier = Modifier) {
    val loc = remember(lat, lon) { skyLocation(lat, lon) }
    val dayStart = remember(now / HOUR) {
        Instant.ofEpochMilli(now).atZone(ZoneId.systemDefault()).toLocalDate().atStartOfDay(ZoneId.systemDefault()).toInstant().toEpochMilli()
    }
    val today = remember(dayStart, loc) { Celestial.sunTimes(dayStart + 12 * HOUR, loc) }
    val yesterday = remember(dayStart, loc) { Celestial.sunTimes(dayStart - 12 * HOUR, loc) }
    val tomorrow = remember(dayStart, loc) { Celestial.sunTimes(dayStart + 36 * HOUR, loc) }
    val sunTrack = remember(dayStart, loc) { (0..180).map { dayStart + it * 8 * 60_000L to Celestial.sunPosition(dayStart + it * 8 * 60_000L, loc) } }
    val moonTrack = remember(now / (10 * 60_000), loc) { (-45..45).map { Celestial.moonPosition(now + it * 12 * 60_000L, loc) } }
    val stars = remember {
        val r = Random(7)
        List(46) { Triple(PI * (0.06 + r.nextDouble() * 0.88), kotlin.math.sqrt(0.12 + r.nextDouble() * 0.86), 0.35 + r.nextDouble() * 1.05) }
    }

    val sun = Celestial.sunPosition(now, loc)
    val moon = Celestial.moonPosition(now, loc)
    val (lit, phase) = Celestial.moonPhase(now)
    val pal = Celestial.paletteAt(sun.alt)
    val sunUp = sun.alt > -0.833
    val moonUp = moon.alt > -0.5
    val facingSouth = loc.lat >= 0

    // the ring's window
    fun ok(v: Double, fallback: Long) = if (v.isNaN()) fallback.toDouble() else v
    val rise = ok(today.sunrise, dayStart + 6 * HOUR + 15 * 60_000)
    val set = ok(today.sunset, dayStart + 18 * HOUR + 15 * 60_000)
    val isDayWin = now >= rise && now <= set
    val (winStart, winEnd) = when {
        isDayWin -> rise to set
        now < rise -> ok(yesterday.sunset, (set - DAY).toLong()) to rise
        else -> set to ok(tomorrow.sunrise, (rise + DAY).toLong())
    }
    fun frac(t: Double) = ((t - winStart) / (winEnd - winStart)).coerceIn(0.0, 1.0)
    val nowFrac = frac(now.toDouble())
    val bands = if (isDayWin) listOf(Triple(today.sunrise, today.goldenEnd, 0xFFFFA55C), Triple(today.goldenStart, today.sunset, 0xFFFFA55C))
    else listOf(Triple(winStart, if (now < rise) yesterday.dusk else today.dusk, 0xFFFF639C), Triple(if (now < rise) today.dawn else tomorrow.dawn, winEnd, 0xFF9E8CFC))

    val darkness = ((-sun.alt - 2) / 12).coerceIn(0.0, 1.0) * (if (moonUp) 1 - 0.35 * lit else 1.0)
    val horizonGlow = (1 - abs(sun.alt - 1) / 12).coerceIn(0.0, 1.0)
    val lowSun = (1 - sun.alt / 20).coerceIn(0.0, 1.0)
    val phaseText = Celestial.phaseLabel(sun.alt, now, today)
    val litRight = (phase < 0.5) == facingSouth

    val inf = rememberInfiniteTransition(label = "sky")
    val twinkle by inf.animateFloat(0.35f, 1f, infiniteRepeatable(tween(2600, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "tw")
    val breathe by inf.animateFloat(0.92f, 1.08f, infiniteRepeatable(tween(4500, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "br")
    val spin by inf.animateFloat(0f, 360f, infiniteRepeatable(tween(24_000, easing = LinearEasing)), label = "sp")
    val ping by inf.animateFloat(0f, 1f, infiniteRepeatable(tween(2400, easing = LinearEasing)), label = "pg")
    val measurer = rememberTextMeasurer()

    val nextEvent = when {
        !today.sunrise.isNaN() && now < today.sunrise -> "Sunrise in ${span((today.sunrise - now).toLong())}"
        !today.goldenStart.isNaN() && now < today.goldenStart -> "Sunset in ${span((today.sunset - now).toLong())}"
        !today.sunset.isNaN() && now < today.sunset -> "Golden hour · sunset in ${span((today.sunset - now).toLong())}"
        !tomorrow.sunrise.isNaN() -> "Sunrise in ${span((tomorrow.sunrise - now).toLong())}"
        else -> ""
    }
    val daylight = if (today.sunrise.isNaN() || today.sunset.isNaN()) null else span((today.sunset - today.sunrise).toLong())

    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(Brand.Surface)
        .border(1.dp, Brand.Line, RoundedCornerShape(20.dp)).padding(horizontal = 12.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Canvas(Modifier.fillMaxWidth().aspectRatio(280f / 176f)) {
            val s = size.width / 280f                  // web viewBox units → px
            val cx = 140f * s; val cy = 142f * s
            val skyR = 104f * s; val proj = 96f * s; val ringR = 118f * s
            fun X(x: Float) = cx + (x - 140f) * s
            fun Y(y: Float) = cy + (y - 142f) * s
            fun sky(p: SkyPos): Offset {
                val a = p.alt * PI / 180; val z = p.az * PI / 180
                return Offset((cx + proj * cos(a) * sin(z) * (if (facingSouth) 1 else -1)).f(), (cy - proj * sin(a)).f())
            }
            fun arch(r: Float, f: Double): Offset { val rad = PI * (1 - f); return Offset((cx + r * cos(rad)).f(), (cy - r * sin(rad)).f()) }
            fun ringArc(f1: Double, f2: Double, color: Color, width: Float, alpha: Float = 1f, round: Boolean = true) {
                if (f2 <= f1) return
                drawArc(color, (180 + 180 * f1).f(), (180 * (f2 - f1)).f(), false, Offset(cx - ringR, cy - ringR), Size(ringR * 2, ringR * 2),
                    alpha = alpha, style = Stroke(width, cap = if (round) StrokeCap.Round else StrokeCap.Butt))
            }

            // outer ring: this half of your day
            ringArc(0.0, 1.0, Color.White, 4.5f * s, 0.1f)
            bands.forEach { (a, b, col) -> if (!a.isNaN() && !b.isNaN()) ringArc(frac(a), frac(b), c(col), 4.5f * s, 0.32f, round = false) }
            ringArc(0.0, nowFrac, c(pal.orb), 4.5f * s, 0.3f)
            var t = (winStart / HOUR).toLong().plus(1) * HOUR
            while (t < winEnd) {
                val f = frac(t.toDouble()); drawLine(Color.White.copy(alpha = 0.28f), arch(ringR + 5 * s, f), arch(ringR + 8.5f * s, f), 0.8f * s)
                t += HOUR
            }
            blocks.filter { it.kind != "routine" && it.status != "superseded" }.forEach { b ->
                val f1 = frac(ms(b.start_at).toDouble()); val f2 = frac(ms(b.end_at).toDouble())
                ringArc(f1, f2, Status.of(b, now), 5f * s, if (b.status == "done") 0.45f else 0.95f)
            }

            // the sky
            val dome = Path().apply { addArc(Rect(cx - skyR, cy - skyR, cx + skyR, cy + skyR), 180f, 180f); close() }
            clipPath(dome) {
                drawRect(Brush.verticalGradient(listOf(c(pal.top), c(pal.mid), c(pal.horizon)), cy - skyR, cy), Offset(cx - skyR, cy - skyR), Size(skyR * 2, skyR))
                val sp = sky(sun)
                val gx = sp.x.coerceIn(cx - skyR, cx + skyR)
                drawOval(Brush.radialGradient(listOf(c(pal.glow).copy(alpha = 0.85f), c(pal.glow).copy(alpha = 0.2f), Color.Transparent),
                    Offset(gx, cy), 96f * s), Offset(gx - 96 * s, cy - 46 * s), Size(192 * s, 92 * s), alpha = horizonGlow.f())

                if (darkness > 0.02) stars.forEachIndexed { i, (a, rr, r) ->
                    val p = Offset((cx + skyR * rr * cos(a)).f(), (cy - 12 * s - skyR * rr * sin(a) * 0.95).f())
                    if (p.y < cy - 14 * s) {
                        val tw = if (i % 3 == 0) twinkle else if (i % 3 == 1) 1.35f - twinkle else 0.75f
                        drawCircle(Color(0xFFEEF2FF), (r * s).f(), p, alpha = (darkness * tw).f().coerceIn(0f, 1f))
                    }
                }

                // today's sun track (dashed) and the part already walked (solid)
                fun trackPath(pts: List<SkyPos>): Path = Path().apply {
                    var pen = false
                    pts.forEach { p -> if (p.alt > -0.5) { val o = sky(p); if (pen) lineTo(o.x, o.y) else moveTo(o.x, o.y); pen = true } else pen = false }
                }
                drawPath(trackPath(sunTrack.map { it.second }), c(pal.orb), alpha = 0.28f,
                    style = Stroke(1f * s, pathEffect = PathEffect.dashPathEffect(floatArrayOf(2 * s, 3.5f * s))))
                drawPath(trackPath(sunTrack.filter { it.first <= now }.map { it.second }), c(pal.orb), alpha = 0.55f, style = Stroke(1.2f * s, cap = StrokeCap.Round))
                if (moonUp) drawPath(trackPath(moonTrack), Color(0xFFC9D2F5), alpha = 0.18f,
                    style = Stroke(1f * s, pathEffect = PathEffect.dashPathEffect(floatArrayOf(1 * s, 3 * s))))

                // moon: real phase shape, pale in daylight
                if (moonUp) {
                    val mp = sky(moon); val mr = 6.8f * s
                    translate(mp.x, mp.y) {
                        val a = if (sunUp) 0.6f else 1f
                        if (!sunUp) drawCircle(Brush.radialGradient(listOf(Color(0xFFF1F5F9).copy(alpha = 0.5f), Color(0xFF9E8CFC).copy(alpha = 0.18f), Color.Transparent),
                            Offset.Zero, (12 + 10 * lit).f() * s * breathe), (12 + 10 * lit).f() * s * breathe, Offset.Zero)
                        drawCircle(Color(0xFF1B2140), mr, Offset.Zero, alpha = 0.85f * a)
                        drawPath(moonLit(mr, lit, litRight), Color(0xFFEEF1F8), alpha = a)
                    }
                }

                // sun: warmer and bigger near the horizon
                if (sun.alt > -3) {
                    val halo = c(Celestial.mix(0xFFFFEF5C, 0xFFF16153, lowSun))
                    val core = c(Celestial.mix(0xFFFFFBE0, 0xFFFF8A3D, lowSun))
                    translate(sp.x, sp.y) {
                        val gr = (18 + lowSun * 10).f() * s * breathe
                        drawCircle(Brush.radialGradient(listOf(Color.White, halo.copy(alpha = 0.85f), halo.copy(alpha = 0.2f), Color.Transparent), Offset.Zero, gr), gr, Offset.Zero)
                        if (sun.alt > 4) rotate(spin, Offset.Zero) {
                            for (i in 0 until 12) {
                                val ang = i * PI / 6; val r1 = 10.5f * s; val r2 = (if (i % 2 == 1) 13f else 15.5f) * s
                                drawLine(halo.copy(alpha = 0.8f), Offset((r1 * cos(ang)).f(), (r1 * sin(ang)).f()), Offset((r2 * cos(ang)).f(), (r2 * sin(ang)).f()), 1.2f * s, StrokeCap.Round)
                            }
                        }
                        drawCircle(core, 7f * s, Offset.Zero)
                    }
                }

                // hills: the sun and moon set behind them
                val back = Path().apply {
                    moveTo(X(30f), Y(142f)); lineTo(X(30f), Y(133f))
                    quadraticTo(X(58f), Y(123f), X(90f), Y(130f)); quadraticTo(X(122f), Y(137f), X(150f), Y(127f))
                    quadraticTo(X(178f), Y(117f), X(208f), Y(129f)); quadraticTo(X(238f), Y(141f), X(252f), Y(132f))
                    lineTo(X(252f), Y(142f)); close()
                }
                val front = Path().apply {
                    moveTo(X(30f), Y(142f)); lineTo(X(30f), Y(137f))
                    quadraticTo(X(72f), Y(130f), X(112f), Y(136f)); quadraticTo(X(152f), Y(142f), X(182f), Y(134f))
                    quadraticTo(X(212f), Y(126f), X(252f), Y(136f)); lineTo(X(252f), Y(142f)); close()
                }
                drawPath(back, c(Celestial.mix(pal.horizon, 0xFF000000, 0.72)))
                drawPath(back, c(pal.glow), alpha = (0.35 * horizonGlow).f(), style = Stroke(0.8f * s))
                drawPath(front, c(Celestial.mix(pal.horizon, 0xFF000000, 0.88)))
                if (!sunUp) listOf(70f to 137.5f, 77f to 138.5f, 150f to 136.5f, 156f to 137.2f, 213f to 137.6f).forEachIndexed { i, (x, y) ->
                    drawCircle(Color(0xFFFFEF5C), 0.7f * s, Offset(X(x), Y(y)), alpha = if (i % 2 == 0) twinkle * 0.75f else 0.6f)
                }
            }
            drawArc(Color.White.copy(alpha = 0.14f), 180f, 180f, false, Offset(cx - skyR, cy - skyR), Size(skyR * 2, skyR * 2), style = Stroke(1f * s))
            drawLine(Color.White.copy(alpha = 0.22f), Offset(cx - ringR - 6 * s, cy), Offset(cx + ringR + 6 * s, cy), 1.2f * s)

            // where we are in this half of the day
            val bp = arch(ringR, nowFrac)
            drawCircle(c(pal.orb), (7 + 8 * ping) * s, bp, alpha = 0.3f * (1 - ping))
            drawCircle(Color.Black, 5.2f * s, bp); drawCircle(c(pal.orb), 4f * s, bp)

            // labels
            fun label(text: String, x: Float, y: Float, size: Float, color: Color, weight: FontWeight = FontWeight.Normal) {
                val m = measurer.measure(text, TextStyle(fontSize = (size * s / density).sp, color = color, fontFamily = FontFamily.Monospace, fontWeight = weight))
                drawText(m, topLeft = Offset(x - m.size.width / 2f, y - m.size.height / 2f))
            }
            val dim = Color.White.copy(alpha = 0.55f)
            label((if (isDayWin) "RISE " else "SET ") + CLOCK.format(Instant.ofEpochMilli(winStart.toLong())), cx - skyR, cy + 12 * s, 8f, dim)
            label(if (isDayWin && !today.noon.isNaN()) "NOON " + CLOCK.format(Instant.ofEpochMilli(today.noon.toLong())) else Celestial.moonPhaseName(phase).uppercase(),
                cx, cy + 12 * s, 8f, Color.White.copy(alpha = 0.42f))
            label((if (isDayWin) "SET " else "RISE ") + CLOCK.format(Instant.ofEpochMilli(winEnd.toLong())), cx + skyR, cy + 12 * s, 8f, dim)
            label(CLOCK.format(Instant.ofEpochMilli(now)), cx, cy - 32 * s, 20f, Color.White, FontWeight.SemiBold)
            label("${phaseText.uppercase()} · ${sun.alt.roundToInt()}°", cx, cy - 18 * s, 8f, c(pal.orb), FontWeight.SemiBold)
        }
        if (nextEvent.isNotBlank()) Text(nextEvent, fontSize = 12.sp, color = Brand.Ink)
        Text(listOfNotNull(daylight?.let { "☀ $it" }, "☾ ${(lit * 100).roundToInt()}%", if (loc.exact) "⌖ here" else "≈ ${loc.label}").joinToString("  ·  "),
            fontSize = 11.sp, color = Brand.Muted, fontFamily = FontFamily.Monospace)
    }
}

/** The lit part of a moon disc of radius r; k = lit fraction, lit on the right when litRight. */
private fun moonLit(r: Float, k: Double, litRight: Boolean): Path = Path().apply {
    val rx = (r * abs(1 - 2 * k)).toFloat()
    moveTo(0f, -r)
    arcTo(Rect(-r, -r, r, r), -90f, if (litRight) 180f else -180f, false)
    val throughRight = (k < 0.5) == litRight
    arcTo(Rect(-max(rx, 0.01f), -r, max(rx, 0.01f), r), 90f, if (throughRight) -180f else 180f, false)
    close()
}

private fun span(ms: Long): String {
    val m = max(1L, ms / 60_000)
    return if (m >= 60) "${m / 60}h ${"%02d".format(m % 60)}m" else "${m}m"
}


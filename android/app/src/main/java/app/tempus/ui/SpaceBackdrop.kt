package app.tempus.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import kotlin.math.sin

/**
 * The PC dashboard's space, behind Home and the chats: twinkling stars in the TigerBeetle colours, faint
 * nebula light, and now and then a shooting star. Drawn faint ([strength]) so text stays easy to read.
 */
@Composable
fun SpaceBackdrop(modifier: Modifier = Modifier, strength: Float = 1f) {
    val stars = remember {
        var s = 11L
        fun rnd(): Float { s = (s * 16807) % 2147483647; return s / 2147483647f }
        val tints = listOf(Color.White, Color.White, Color.White, Color(0xFF93FDB5), Color(0xFF8AE8FF), Color(0xFF9E8CFC), Color(0xFFFFEF5C))
        List(90) { floatArrayOf(rnd(), rnd(), 0.6f + rnd() * 1.4f, rnd() * 6.28f, (rnd() * tints.size).toInt().toFloat()) to tints }
    }
    val t = rememberInfiniteTransition(label = "space")
    val phase by t.animateFloat(0f, 6.2832f, infiniteRepeatable(tween(7000, easing = LinearEasing)), label = "twinkle")
    val meteor by t.animateFloat(0f, 1f, infiniteRepeatable(tween(14000, easing = LinearEasing), RepeatMode.Restart), label = "meteor")
    val drift by t.animateFloat(0f, 1f, infiniteRepeatable(tween(26000, easing = LinearEasing), RepeatMode.Reverse), label = "drift")
    // the field itself flows slowly (three layers at different speeds, wrapping round: parallax like the PC)
    val flow by t.animateFloat(0f, 1f, infiniteRepeatable(tween(90000, easing = LinearEasing), RepeatMode.Restart), label = "flow")
    Canvas(modifier.fillMaxSize()) {
        val a = strength.coerceIn(0f, 1f)
        // nebula light
        drawCircle(Brush.radialGradient(listOf(Color(0xFF93FDB5).copy(alpha = 0.10f * a), Color.Transparent),
            center = Offset(size.width * (0.1f + 0.05f * drift), size.height * 0.08f), radius = size.width * 0.8f))
        drawCircle(Brush.radialGradient(listOf(Color(0xFF9E8CFC).copy(alpha = 0.09f * a), Color.Transparent),
            center = Offset(size.width * 0.95f, size.height * (0.35f + 0.04f * drift)), radius = size.width * 0.9f))
        drawCircle(Brush.radialGradient(listOf(Color(0xFFFF639C).copy(alpha = 0.05f * a), Color.Transparent),
            center = Offset(size.width * 0.4f, size.height * 0.95f), radius = size.width))
        // stars
        stars.forEachIndexed { i, (v, tints) ->
            val tw = 0.35f + 0.65f * (0.5f + 0.5f * sin(phase + v[3]))
            val speed = 1f + (i % 3)  // near stars move faster
            val x = ((v[0] - flow * 0.5f * speed) % 1f + 1f) % 1f
            val y = ((v[1] + flow * 0.2f * speed) % 1f + 1f) % 1f
            drawCircle(tints[v[4].toInt()].copy(alpha = 0.8f * tw * a), radius = v[2] * (0.8f + 0.25f * (i % 3)),
                center = Offset(x * size.width, y * size.height))
        }
        // a shooting star in the first 8% of each cycle
        if (meteor < 0.08f) {
            val p = meteor / 0.08f
            val head = Offset(size.width * (0.85f - 0.5f * p), size.height * (0.06f + 0.18f * p))
            val tail = Offset(head.x + 90f, head.y - 32f)
            drawLine(Brush.linearGradient(listOf(Color.White.copy(alpha = (1f - p) * 0.9f * a), Color.Transparent), head, tail),
                head, tail, strokeWidth = 2.2f, cap = StrokeCap.Round)
        }
    }
}

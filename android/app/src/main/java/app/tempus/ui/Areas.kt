package app.tempus.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Life areas: the same hues as the PC dashboard, lighter on dark backgrounds. */
object Areas {
    private val light = mapOf(
        "work" to 0xFF3E63DD, "learning" to 0xFFD99400, "health" to 0xFF2F9E6E, "home" to 0xFFEF6F52,
        "money" to 0xFF12A3A3, "people" to 0xFFD9488F, "other" to 0xFF6B7690,
    )
    private val dark = mapOf(
        "work" to 0xFF4DAAFF, "learning" to 0xFFFFA55C, "health" to 0xFF5FD39A, "home" to 0xFFFF8A6B,
        "money" to 0xFF2DD4BF, "people" to 0xFFFF639C, "other" to 0xFF9A9A9A,
    )
    val labels = mapOf("work" to "Work", "learning" to "Learning", "health" to "Health", "home" to "Home",
        "money" to "Money", "people" to "People", "other" to "Other")

    fun color(area: String?, darkTheme: Boolean = false): Color =
        Color((if (darkTheme) dark else light)[area] ?: (if (darkTheme) dark else light).getValue("other"))
}

@Composable
fun areaColor(area: String?): Color = Areas.color(area, isSystemInDarkTheme())

/** A cover generated from the title and area: same title, same picture (matches the PC's Cover). */
@Composable
fun Cover(title: String, area: String?, height: Dp = 112.dp, modifier: Modifier = Modifier) {
    val c = areaColor(area)
    var h = title.fold(2166136261L.toInt()) { acc, ch -> (acc xor ch.code) * 16777619 }
    fun r(): Float { h = h xor (h ushr 15); h *= 0x2c1b3c6d; h = h xor (h ushr 12); return ((h ushr 1) % 10000) / 10000f }
    val shapes = List(5) { i -> listOf(0.08f + r() * 0.84f, 0.1f + r() * 0.8f, 0.14f + r() * 0.26f, 0.18f + r() * 0.35f, (i % 3).toFloat(), r() * 60f) }
    val wave = 0.4f + r() * 0.3f
    Canvas(modifier.fillMaxWidth().height(height).clip(RoundedCornerShape(20.dp))) {
        drawRect(c.copy(alpha = 0.14f))
        shapes.forEach { sh ->
            val (x, y, rad, alpha, kind) = sh
            val rot = sh[5]
            val center = Offset(x * size.width, y * size.height)
            val px = rad * size.minDimension * 1.4f
            if (kind == 2f) rotate(rot, center) {
                drawRoundRect(c.copy(alpha = alpha), Offset(center.x - px / 2, center.y - px / 2), Size(px, px), CornerRadius(px / 3))
            } else drawCircle(c.copy(alpha = alpha), radius = if (kind == 1f) px / 2 else px / 1.4f, center = center)
        }
        val p = Path().apply {
            moveTo(0f, wave * size.height)
            cubicTo(size.width * 0.3f, (wave - 0.18f) * size.height, size.width * 0.6f, (wave + 0.18f) * size.height, size.width, (wave - 0.06f) * size.height)
            lineTo(size.width, size.height); lineTo(0f, size.height); close()
        }
        drawPath(p, c.copy(alpha = 0.16f))
    }
}

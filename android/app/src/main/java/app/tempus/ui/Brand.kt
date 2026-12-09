package app.tempus.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * The phone's visual system, from the owner's references: a soft lavender wash behind everything,
 * white rounded cards, one glass card per screen, violet only for the AI and the primary action,
 * a floating pill navigation with a raised centre "+".
 */
object Brand {
    val Violet = Color(0xFF7C5CFC)
    val VioletDeep = Color(0xFF5B3FD6)
    val VioletSoft = Color(0xFFECE7FF)
    val Ink = Color(0xFF1F1D2B)
    val Muted = Color(0xFF7A7891)
    val Mist = Color(0xFFF5F3FC)
    val Good = Color(0xFF2F9E6E)
    val Warn = Color(0xFFF0506E)
}

/** Lavender wash with two soft glows, like the reference phones. */
fun Modifier.lavender(dark: Boolean): Modifier = this.background(
    Brush.verticalGradient(
        if (dark) listOf(Color(0xFF1B1730), Color(0xFF13121B))
        else listOf(Color(0xFFEDE6FF), Color(0xFFF7F3FF), Color(0xFFF5F3FC)),
    ),
)

@Composable
fun SoftCard(modifier: Modifier = Modifier, radius: Dp = 24.dp, color: Color = MaterialTheme.colorScheme.surface, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.shadow(10.dp, RoundedCornerShape(radius), ambientColor = Brand.Violet.copy(alpha = 0.10f), spotColor = Brand.Violet.copy(alpha = 0.14f))
            .clip(RoundedCornerShape(radius)).background(color),
        content = content,
    )
}

/** The one glass surface per screen (progress card). */
@Composable
fun GlassCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.clip(RoundedCornerShape(28.dp))
            .background(Brush.linearGradient(listOf(Color.White.copy(alpha = 0.78f), Brand.VioletSoft.copy(alpha = 0.55f))))
            .border(1.dp, Color.White.copy(alpha = 0.8f), RoundedCornerShape(28.dp)),
        content = content,
    )
}

/** Progress ring (today's progress, focus countdown). */
@Composable
fun Ring(progress: Float, size: Dp, stroke: Dp, color: Color = Brand.Violet, track: Color = Brand.VioletSoft, content: @Composable BoxScope.() -> Unit = {}) {
    val p by animateFloatAsState(progress.coerceIn(0f, 1f), tween(900), label = "ring")
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val w = stroke.toPx()
            val inset = w / 2
            val arc = Size(this.size.width - w, this.size.height - w)
            drawArc(track, -90f, 360f, false, Offset(inset, inset), arc, style = Stroke(w, cap = StrokeCap.Round))
            drawArc(Brush.sweepGradient(listOf(color.copy(alpha = 0.55f), color, color)), -90f, 360f * p, false,
                Offset(inset, inset), arc, style = Stroke(w, cap = StrokeCap.Round))
        }
        content()
    }
}

@Composable
fun Pill(text: String, selected: Boolean, count: Int? = null, onClick: () -> Unit) {
    Row(
        Modifier.clip(RoundedCornerShape(50)).background(if (selected) Brand.Ink else MaterialTheme.colorScheme.surface)
            .clickable(onClick = onClick).padding(start = if (count != null) 6.dp else 16.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        count?.let {
            Box(Modifier.size(26.dp).clip(CircleShape).background(if (selected) Color(0xFFC9F27A) else MaterialTheme.colorScheme.surfaceVariant),
                contentAlignment = Alignment.Center) { Text("$it", fontWeight = FontWeight.Bold, fontSize = 12.sp, color = Brand.Ink) }
        }
        Text(text, color = if (selected) Color.White else MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Medium, fontSize = 14.sp)
    }
}

data class NavItem(val key: String, val label: String, val icon: ImageVector)

/** Floating pill navigation with a raised violet centre "+". */
@Composable
fun PillNav(items: List<NavItem>, selected: String, onSelect: (String) -> Unit, onAdd: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.shadow(18.dp, RoundedCornerShape(36.dp), spotColor = Brand.Violet.copy(alpha = 0.3f))
            .clip(RoundedCornerShape(36.dp)).background(MaterialTheme.colorScheme.surface).padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        val half = items.size / 2
        items.forEachIndexed { i, it ->
            if (i == half) {
                Box(Modifier.size(52.dp).shadow(10.dp, CircleShape, spotColor = Brand.Violet).clip(CircleShape)
                    .background(Brush.linearGradient(listOf(Color(0xFF9A82FF), Brand.Violet))).clickable(onClick = onAdd),
                    contentAlignment = Alignment.Center) { Text("+", color = Color.White, fontSize = 28.sp, fontWeight = FontWeight.Light) }
            }
            val on = it.key == selected
            Column(
                Modifier.clip(RoundedCornerShape(22.dp)).background(if (on) Brand.VioletSoft else Color.Transparent)
                    .clickable { onSelect(it.key) }.padding(horizontal = 12.dp, vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Icon(it.icon, it.label, tint = if (on) Brand.Violet else Brand.Muted, modifier = Modifier.size(22.dp))
                Text(it.label, fontSize = 11.sp, color = if (on) Brand.Violet else Brand.Muted, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal)
            }
        }
    }
}

@Composable
fun CircleIcon(icon: ImageVector, desc: String, onClick: () -> Unit, filled: Boolean = false, dot: Boolean = false) {
    Box {
        Box(Modifier.size(44.dp).clip(CircleShape).background(if (filled) Brand.Violet else MaterialTheme.colorScheme.surface)
            .clickable(onClick = onClick), contentAlignment = Alignment.Center) {
            Icon(icon, desc, tint = if (filled) Color.White else MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(20.dp))
        }
        if (dot) Box(Modifier.align(Alignment.TopEnd).padding(8.dp).size(9.dp).clip(CircleShape).background(Brand.Warn))
    }
}

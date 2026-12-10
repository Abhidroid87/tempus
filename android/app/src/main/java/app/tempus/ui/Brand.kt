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
 * The phone's visual system, the same as the PC: true black, Notion-like flat tiles with hairline
 * borders, colour that means status (Status below), violet only for the AI and the primary action,
 * a floating pill navigation with a raised centre "+".
 */
object Brand {
    val Violet = Color(0xFFA18BFF)
    val VioletDeep = Color(0xFF7C5CFC)
    val VioletSoft = Color(0xFF1D1733)
    val Ink = Color(0xFFEDEDEE)        // strong neutral: selected pills (with OnInk text)
    val OnInk = Color(0xFF000000)
    val Muted = Color(0xFF8B8B92)
    val Mist = Color(0xFF000000)       // page
    val Surface = Color(0xFF0E0E10)    // tiles
    val Raised = Color(0xFF19191C)     // pressed / selected surfaces
    val Line = Color(0xFF26262B)       // hairline borders
    val Good = Color(0xFF22E58B)
    val Warn = Color(0xFFFF4D6D)
}

/** Status colours, the same everywhere (PC: web/src/lib/status.ts). */
object Status {
    val Progress = Color(0xFF22E58B)   // running / in progress
    val Planned = Color(0xFF38BDF8)    // upcoming
    val Done = Color(0xFF2FA36B)
    val Missed = Color(0xFFFF4D6D)     // missed, overdue, not done
    val Paused = Color(0xFFFBBF24)

    fun of(block: app.tempus.data.RBlock, now: Long = System.currentTimeMillis()): Color = when {
        block.status == "active" -> Progress
        block.status == "done" -> Done
        block.status == "paused" -> Paused
        block.status == "missed" || (block.status == "planned" && app.tempus.data.ms(block.end_at) < now) -> Missed
        else -> Planned
    }

    fun label(block: app.tempus.data.RBlock, now: Long = System.currentTimeMillis()): String = when (of(block, now)) {
        Progress -> "In progress"; Done -> "Done"; Paused -> "Paused"; Missed -> "Missed"; else -> "Planned"
    }
}

/** The page: true black (the name stays so every screen keeps working). */
fun Modifier.lavender(@Suppress("UNUSED_PARAMETER") dark: Boolean = true): Modifier = this.background(Brand.Mist)

/** A flat tile with a hairline border (Notion-like). */
@Composable
fun SoftCard(modifier: Modifier = Modifier, radius: Dp = 16.dp, color: Color = MaterialTheme.colorScheme.surface, border: Color = Brand.Line,
             content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.clip(RoundedCornerShape(radius)).background(color).border(1.dp, border, RoundedCornerShape(radius)), content = content)
}

/** A tile lit in a status colour (the running block, a missed one): tinted surface, coloured border. */
@Composable
fun StatusCard(color: Color, modifier: Modifier = Modifier, radius: Dp = 18.dp, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.clip(RoundedCornerShape(radius))
            .background(Brush.linearGradient(listOf(color.copy(alpha = 0.16f), Brand.Surface, Brand.Surface)))
            .border(1.dp, color.copy(alpha = 0.55f), RoundedCornerShape(radius)),
        content = content,
    )
}

/** The one highlighted surface per screen (progress card): a faint violet sheen on black. */
@Composable
fun GlassCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.clip(RoundedCornerShape(20.dp))
            .background(Brush.linearGradient(listOf(Brand.VioletSoft, Brand.Surface)))
            .border(1.dp, Brand.Violet.copy(alpha = 0.25f), RoundedCornerShape(20.dp)),
        content = content,
    )
}

/** Progress ring (today's progress, focus countdown). */
@Composable
fun Ring(progress: Float, size: Dp, stroke: Dp, color: Color = Brand.Violet, track: Color = Brand.Raised, content: @Composable BoxScope.() -> Unit = {}) {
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
            .border(1.dp, if (selected) Brand.Ink else Brand.Line, RoundedCornerShape(50))
            .clickable(onClick = onClick).padding(start = if (count != null) 6.dp else 16.dp, end = 16.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        count?.let {
            Box(Modifier.size(26.dp).clip(CircleShape).background(if (selected) Brand.OnInk else MaterialTheme.colorScheme.surfaceVariant),
                contentAlignment = Alignment.Center) { Text("$it", fontWeight = FontWeight.Bold, fontSize = 12.sp, color = if (selected) Brand.Ink else MaterialTheme.colorScheme.onSurface) }
        }
        Text(text, color = if (selected) Brand.OnInk else MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Medium, fontSize = 14.sp)
    }
}

data class NavItem(val key: String, val label: String, val icon: ImageVector)

/** Floating pill navigation with a raised violet centre "+". */
@Composable
fun PillNav(items: List<NavItem>, selected: String, onSelect: (String) -> Unit, onAdd: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.clip(RoundedCornerShape(36.dp)).background(Brand.Surface.copy(alpha = 0.96f))
            .border(1.dp, Brand.Line, RoundedCornerShape(36.dp)).padding(horizontal = 10.dp, vertical = 8.dp),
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
                Modifier.clip(RoundedCornerShape(22.dp)).background(if (on) Brand.Raised else Color.Transparent)
                    .clickable { onSelect(it.key) }.padding(horizontal = 12.dp, vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Icon(it.icon, it.label, tint = if (on) Brand.Ink else Brand.Muted, modifier = Modifier.size(22.dp))
                Text(it.label, fontSize = 11.sp, color = if (on) Brand.Ink else Brand.Muted, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal)
            }
        }
    }
}

@Composable
fun CircleIcon(icon: ImageVector, desc: String, onClick: () -> Unit, filled: Boolean = false, dot: Boolean = false) {
    Box {
        Box(Modifier.size(44.dp).clip(CircleShape).background(if (filled) Brand.Violet else MaterialTheme.colorScheme.surface)
            .border(1.dp, if (filled) Brand.Violet else Brand.Line, CircleShape)
            .clickable(onClick = onClick), contentAlignment = Alignment.Center) {
            Icon(icon, desc, tint = if (filled) Color.White else MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(20.dp))
        }
        if (dot) Box(Modifier.align(Alignment.TopEnd).padding(8.dp).size(9.dp).clip(CircleShape).background(Brand.Warn))
    }
}

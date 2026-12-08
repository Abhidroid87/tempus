package app.tempus.ui

import android.provider.Settings
import androidx.compose.animation.core.*
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp

/** True when the user turned animations off in Android's developer/accessibility settings. */
@Composable
fun reducedMotion(): Boolean {
    val ctx = LocalContext.current
    return remember { Settings.Global.getFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

/** The AI's "thinking" state: a slow drift of colour behind the content instead of a spinner. */
@Composable
fun ThinkingAura(text: String, modifier: Modifier = Modifier) {
    val still = reducedMotion()
    val t by rememberInfiniteTransition(label = "aura").animateFloat(0f, 1f,
        infiniteRepeatable(tween(5000, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "t")
    val a = MaterialTheme.colorScheme.primary
    val b = GoalColor
    Box(modifier.clip(RoundedCornerShape(16.dp)).drawBehind {
        val p = if (still) 0.5f else t
        drawRect(Brush.radialGradient(listOf(a.copy(alpha = 0.22f), a.copy(alpha = 0f)),
            center = Offset(size.width * (0.2f + 0.5f * p), size.height * 0.3f), radius = size.maxDimension * 0.7f))
        drawRect(Brush.radialGradient(listOf(b.copy(alpha = 0.2f), b.copy(alpha = 0f)),
            center = Offset(size.width * (0.8f - 0.5f * p), size.height * 0.8f), radius = size.maxDimension * 0.7f))
    }.padding(horizontal = 14.dp, vertical = 10.dp)) {
        Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** "+12 min" rising and fading after a finished block. */
@Composable
fun EarnedPop(minutes: Int, key: Int) {
    if (key == 0 || minutes <= 0) return
    val anim = remember(key) { Animatable(0f) }
    LaunchedEffect(key) { anim.snapTo(0f); anim.animateTo(1f, tween(1400, easing = LinearOutSlowInEasing)) }
    val v = anim.value
    if (v >= 1f) return
    Text("+$minutes min earned", Modifier.offset(y = (-24 * v).dp).background(Tier3.copy(alpha = 0.15f * (1 - v)), RoundedCornerShape(99.dp))
        .padding(horizontal = 10.dp, vertical = 4.dp), color = Tier3.copy(alpha = 1 - v * 0.8f), style = MaterialTheme.typography.labelLarge)
}

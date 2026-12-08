package app.tempus.ui

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp

// Same accent as the PC dashboard (ActivityWatch-style blue); Material You colours on Android 12+.
private val Accent = Color(0xFF0A78FF)
val GoalColor = Color(0xFF8E5CF7)
val Tier1 = Color(0xFFE5484D)
val Tier2 = Color(0xFF0A78FF)
val Tier3 = Color(0xFF30A46C)

@Composable
fun TempusTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    val ctx = LocalContext.current
    val scheme = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S -> if (dark) dynamicDarkColorScheme(ctx) else dynamicLightColorScheme(ctx)
        dark -> darkColorScheme(primary = Accent, secondary = GoalColor)
        else -> lightColorScheme(primary = Accent, secondary = GoalColor)
    }
    // Rounder, softer surfaces and buttons than the Material defaults.
    val shapes = androidx.compose.material3.Shapes(
        extraSmall = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
        small = androidx.compose.foundation.shape.RoundedCornerShape(14.dp),
        medium = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
        large = androidx.compose.foundation.shape.RoundedCornerShape(26.dp),
        extraLarge = androidx.compose.foundation.shape.RoundedCornerShape(32.dp),
    )
    MaterialTheme(colorScheme = scheme, shapes = shapes, content = content)
}

fun tierColor(tier: Int?) = when (tier) { 1 -> Tier1; 3 -> Tier3; null -> GoalColor; else -> Tier2 }

package app.tempus.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

// Tempus's own lavender look on every phone (no Material You), matching the PC dashboard:
// violet is the AI and the primary action; life areas carry their own hues (Areas.kt).
val GoalColor = Color(0xFFB06CF4)
val Tier1 = Color(0xFFF0506E)
val Tier2 = Color(0xFF7C5CFC)
val Tier3 = Color(0xFF2F9E6E)

private val Light = lightColorScheme(
    primary = Brand.Violet, onPrimary = Color.White, primaryContainer = Brand.VioletSoft, onPrimaryContainer = Brand.VioletDeep,
    secondary = GoalColor, secondaryContainer = Color(0xFFF1E6FF), onSecondaryContainer = Color(0xFF4A2380),
    background = Brand.Mist, onBackground = Brand.Ink, surface = Color.White, onSurface = Brand.Ink,
    surfaceVariant = Color(0xFFF1EFF8), onSurfaceVariant = Brand.Muted, outline = Color(0xFFD9D6E8), outlineVariant = Color(0xFFE7E5F2),
    error = Tier1,
)
private val Dark = darkColorScheme(
    primary = Color(0xFF9C84FF), onPrimary = Color(0xFF1B1235), primaryContainer = Color(0xFF2A2442), onPrimaryContainer = Color(0xFFE4DCFF),
    secondary = Color(0xFFC79BFF), secondaryContainer = Color(0xFF34284A), onSecondaryContainer = Color(0xFFEBDDFF),
    background = Color(0xFF13121B), onBackground = Color(0xFFECEBF5), surface = Color(0xFF1D1A28), onSurface = Color(0xFFECEBF5),
    surfaceVariant = Color(0xFF262236), onSurfaceVariant = Color(0xFFA19FB8), outline = Color(0xFF3A3650), outlineVariant = Color(0xFF2F2C40),
    error = Color(0xFFFF7A90),
)

@Composable
fun TempusTheme(content: @Composable () -> Unit) {
    val shapes = androidx.compose.material3.Shapes(
        extraSmall = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
        small = androidx.compose.foundation.shape.RoundedCornerShape(14.dp),
        medium = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
        large = androidx.compose.foundation.shape.RoundedCornerShape(26.dp),
        extraLarge = androidx.compose.foundation.shape.RoundedCornerShape(32.dp),
    )
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) Dark else Light, shapes = shapes, content = content)
}

fun tierColor(tier: Int?) = when (tier) { 1 -> Tier1; 3 -> Tier3; null -> GoalColor; else -> Tier2 }

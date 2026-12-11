package app.tempus.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

// Tempus's own look on every phone (no Material You), matching the PC: true black, flat tiles, status
// colours (Brand.kt: Status); mint is the AI and the primary action; life areas keep their hues (Areas.kt).
val GoalColor = Color(0xFFFF639C)
val Tier1 = Color(0xFFF16153)
val Tier2: Color get() = Brand.Violet
val Tier3 = Color(0xFF707070)

private fun dark() = darkColorScheme(
    primary = Brand.Violet, onPrimary = Brand.OnAccent, primaryContainer = Brand.VioletSoft, onPrimaryContainer = Brand.VioletTop,
    secondary = Color(0xFF8AE8FF), secondaryContainer = Color(0xFF0E2A33), onSecondaryContainer = Color(0xFFD6F6FF),
    background = Brand.Mist, onBackground = Brand.Ink, surface = Brand.Surface, onSurface = Brand.Ink,
    surfaceVariant = Brand.Raised, onSurfaceVariant = Brand.Muted, outline = Color(0xFF3A3A3A), outlineVariant = Brand.Line,
    surfaceContainer = Brand.Surface, surfaceContainerHigh = Brand.Raised, surfaceContainerLow = Brand.Surface,
    error = Status.Missed,
)

@Composable
fun TempusTheme(content: @Composable () -> Unit) {
    val shapes = androidx.compose.material3.Shapes(
        extraSmall = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
        small = androidx.compose.foundation.shape.RoundedCornerShape(14.dp),
        medium = androidx.compose.foundation.shape.RoundedCornerShape(16.dp),
        large = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
        extraLarge = androidx.compose.foundation.shape.RoundedCornerShape(26.dp),
    )
    MaterialTheme(colorScheme = dark(), shapes = shapes, content = content)  // always the black theme
}

fun tierColor(tier: Int?) = when (tier) { 1 -> Tier1; 3 -> Tier3; null -> GoalColor; else -> Tier2 }

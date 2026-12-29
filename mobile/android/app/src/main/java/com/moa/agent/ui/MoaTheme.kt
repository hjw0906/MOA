package com.moa.agent.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val MoaBg = Color(0xFF0B0E14)
val MoaSurface = Color(0xFF141B26)
val MoaSidebar = Color(0xFF10151F)
val MoaAccent = Color(0xFF38BDF8)
val MoaPrimary = Color(0xFF2563EB)
val MoaDanger = Color(0xFFDC2626)
val MoaText = Color(0xFFE6EDF3)
val MoaMuted = Color(0xFF94A3B8)

private val MoaDarkColors = darkColorScheme(
    primary = MoaAccent,
    secondary = MoaPrimary,
    background = MoaBg,
    surface = MoaSurface,
    error = MoaDanger,
    onPrimary = Color.Black,
    onBackground = MoaText,
    onSurface = MoaText
)

@Composable
fun MoaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = MoaDarkColors, content = content)
}

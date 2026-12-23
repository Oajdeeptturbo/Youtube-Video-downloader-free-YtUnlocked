package com.singedbeet.ytunlocked

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object YTColors {
    val BgRoot = Color(0xFF090C12)
    val BgPanel = Color(0xFF111622)
    val BgSubPanel = Color(0xFF0D121C)
    val BorderMuted = Color(0xFF252E40)
    val Crimson = Color(0xFFEF4444)
    val CrimsonDark = Color(0xFFB91C1C)
    val Gold = Color(0xFFFBBF24)
    val GoldDark = Color(0xFFB45309)
    val Cyan = Color(0xFF22D3EE)
    val CyanDark = Color(0xFF0284C7)
    val Emerald = Color(0xFF10B981)
    val TextPrimary = Color(0xFFF8FAFC)
    val TextSecondary = Color(0xFF94A3B8)
    val TextMuted = Color(0xFF64748B)
}

private val DarkScheme = darkColorScheme(
    primary = YTColors.Crimson,
    secondary = YTColors.Gold,
    tertiary = YTColors.Cyan,
    background = YTColors.BgRoot,
    surface = YTColors.BgPanel,
    onPrimary = Color.White,
    onSecondary = Color.Black,
    onBackground = YTColors.TextPrimary,
    onSurface = YTColors.TextPrimary,
)

@Composable
fun YTUnlockedTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = DarkScheme,
        content = content,
    )
}

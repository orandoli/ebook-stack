package com.ebookstack.books.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

/** Pure iOS Apple Books OLED Black / Crisp White palette · Strictly ZERO yellow / gold / amber. */
@Immutable
data class AppleBooksColors(
    val isDark: Boolean,
    val bg: Color,
    val surface: Color,
    val surface2: Color,
    val surface3: Color,
    val glass: Color,
    val line: Color,
    val lineStrong: Color,
    val text: Color,
    val muted: Color,
    val dim: Color,
    val blue: Color,
    val blueSoft: Color,
    val gaugeStart: Color,
    val gaugeEnd: Color,
    val green: Color,
    val greenSoft: Color,
    val red: Color,
    val redSoft: Color,
    val pillBg: Color,
    val pillFg: Color,
)

val DarkAppleColors = AppleBooksColors(
    isDark = true,
    bg = Color(0xFF000000),
    surface = Color(0xFF1C1C1E),
    surface2 = Color(0xFF2C2C2E),
    surface3 = Color(0xFF3A3A3C),
    glass = Color(0xEB161618),
    line = Color(0x1AFFFFFF),
    lineStrong = Color(0x2EFFFFFF),
    text = Color(0xFFFFFFFF),
    muted = Color(0xFF98989F),
    dim = Color(0xFF6E6E73),
    blue = Color(0xFF0A84FF),
    blueSoft = Color(0x2E0A84FF),
    gaugeStart = Color(0xFF0088FF),
    gaugeEnd = Color(0xFF32B8FF),
    green = Color(0xFF30D158),
    greenSoft = Color(0x2830D158),
    red = Color(0xFFFF453A),
    redSoft = Color(0x29FF453A),
    pillBg = Color(0xFFFFFFFF),
    pillFg = Color(0xFF000000),
)

val LightAppleColors = AppleBooksColors(
    isDark = false,
    bg = Color(0xFFFFFFFF),
    surface = Color(0xFFF2F2F7),
    surface2 = Color(0xFFE5E5EA),
    surface3 = Color(0xFFD1D1D6),
    glass = Color(0xEBFFFFFF),
    line = Color(0x170F172A),
    lineStrong = Color(0x2B0F172A),
    text = Color(0xFF111114),
    muted = Color(0xFF6E6E73),
    dim = Color(0xFF8E8E93),
    blue = Color(0xFF007AFF),
    blueSoft = Color(0x1F007AFF),
    gaugeStart = Color(0xFF007AFF),
    gaugeEnd = Color(0xFF32ADE6),
    green = Color(0xFF248A3D),
    greenSoft = Color(0x1E248A3D),
    red = Color(0xFFD70015),
    redSoft = Color(0x1AD70015),
    pillBg = Color(0xFF111114),
    pillFg = Color(0xFFFFFFFF),
)

val LocalAppleColors = staticCompositionLocalOf { DarkAppleColors }

@Composable
fun AppleBooksTheme(
    darkTheme: Boolean,
    content: @Composable () -> Unit,
) {
    val palette = if (darkTheme) DarkAppleColors else LightAppleColors
    val m3Scheme = if (darkTheme) {
        darkColorScheme(
            primary = palette.blue,
            onPrimary = Color.White,
            background = palette.bg,
            onBackground = palette.text,
            surface = palette.surface,
            onSurface = palette.text,
            surfaceVariant = palette.surface2,
            onSurfaceVariant = palette.muted,
            outline = palette.lineStrong,
            error = palette.red,
        )
    } else {
        lightColorScheme(
            primary = palette.blue,
            onPrimary = Color.White,
            background = palette.bg,
            onBackground = palette.text,
            surface = palette.surface,
            onSurface = palette.text,
            surfaceVariant = palette.surface2,
            onSurfaceVariant = palette.muted,
            outline = palette.lineStrong,
            error = palette.red,
        )
    }
    CompositionLocalProvider(LocalAppleColors provides palette) {
        MaterialTheme(colorScheme = m3Scheme, content = content)
    }
}

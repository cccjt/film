package com.film.tv.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.darkColorScheme

val Accent = Color(0xFFFF6B00)
val Ink = Color(0xFF0B0B0B)
val SurfaceDark = Color(0xFF151515)
val SurfaceRaised = Color(0xFF212121)
val TextDim = Color(0xFFB9B9B9)
val Divider = Color(0xFF333333)

private val FilmTvColors = darkColorScheme(
    primary = Accent,
    onPrimary = Color.White,
    primaryContainer = Color(0xFF482100),
    onPrimaryContainer = Color.White,
    secondary = Color(0xFFE0E0E0),
    onSecondary = Color.Black,
    background = Ink,
    onBackground = Color.White,
    surface = SurfaceDark,
    onSurface = Color.White,
    surfaceVariant = SurfaceRaised,
    onSurfaceVariant = TextDim,
    border = Accent,
    borderVariant = Divider,
    scrim = Color.Black,
    inverseSurface = Color(0xFFEDEDED),
    inverseOnSurface = Color.Black,
    error = Color(0xFFCF6679),
    onError = Color.Black,
)

@Composable
fun FilmTvTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = FilmTvColors, content = content)
}

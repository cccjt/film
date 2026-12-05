package com.film.tv.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Border
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Card
import androidx.tv.material3.CardDefaults
import androidx.tv.material3.Icon
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Surface
import androidx.tv.material3.Text
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import coil.compose.AsyncImage
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Settings
import com.film.tv.data.Movie
import com.film.tv.data.WatchRecord
import java.util.Locale

@Composable
fun PosterCard(
    movie: Movie,
    imageUrl: String,
    progress: Float?,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    width: androidx.compose.ui.unit.Dp = 152.dp,
) {
    val shape = RoundedCornerShape(10.dp)
    Card(
        onClick = onClick,
        modifier = modifier.width(width),
        shape = CardDefaults.shape(shape = shape),
        colors = CardDefaults.colors(
            containerColor = SurfaceRaised,
            contentColor = Color.White,
            focusedContainerColor = SurfaceRaised,
            focusedContentColor = Color.White,
        ),
        scale = CardDefaults.scale(focusedScale = 1.06f),
        border = CardDefaults.border(
            border = Border(BorderStroke(1.dp, Divider), shape = shape),
            focusedBorder = Border(BorderStroke(3.dp, Accent), shape = shape),
        ),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(2f / 3f)
                .background(Color(0xFF262626)),
        ) {
            Text(
                text = movie.title.take(2),
                modifier = Modifier.align(Alignment.Center),
                color = TextDim,
                fontSize = 20.sp,
            )
            AsyncImage(
                model = imageUrl,
                contentDescription = movie.title,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            if (movie.rating > 0) {
                Box(
                    modifier = Modifier
                        .padding(8.dp)
                        .background(Color(0xCC000000), RoundedCornerShape(4.dp))
                        .padding(horizontal = 6.dp, vertical = 2.dp),
                ) {
                    Text(
                        text = String.format(Locale.US, "%.1f", movie.rating),
                        color = Accent,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
            val fraction = progress?.coerceIn(0f, 1f) ?: 0f
            if (fraction > 0f) {
                Box(
                    modifier = Modifier
                        .align(Alignment.BottomStart)
                        .fillMaxWidth()
                        .height(4.dp)
                        .background(Color(0x66000000)),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth(fraction)
                            .height(4.dp)
                            .background(Accent),
                    )
                }
            }
        }
        Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Text(
                text = movie.title,
                color = Color.White,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val meta = listOfNotNull(
                movie.year.takeIf { it.isNotBlank() && it != "0" },
                movie.category.takeIf { it.isNotBlank() },
            ).joinToString(" · ")
            if (meta.isNotBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(
                    text = meta,
                    color = TextDim,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@Composable
fun SectionTitle(title: String, subtitle: String? = null, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier.padding(start = 32.dp, end = 32.dp, top = 8.dp, bottom = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(width = 4.dp, height = 20.dp)
                .background(Accent, RoundedCornerShape(2.dp)),
        )
        Spacer(Modifier.width(10.dp))
        Text(
            text = title,
            color = Color.White,
            fontSize = 20.sp,
            fontWeight = FontWeight.SemiBold,
        )
        if (!subtitle.isNullOrBlank()) {
            Spacer(Modifier.width(10.dp))
            Text(text = subtitle, color = TextDim, fontSize = 13.sp)
        }
    }
}

@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: Boolean = false,
) {
    Button(
        onClick = onClick,
        modifier = modifier,
        colors = ButtonDefaults.colors(
            containerColor = Accent,
            contentColor = Color.White,
            focusedContainerColor = Color.White,
            focusedContentColor = Color(0xFF1A1A1A),
        ),
        border = ButtonDefaults.border(
            border = Border(BorderStroke(1.dp, Color.Transparent), shape = RoundedCornerShape(8.dp)),
            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = RoundedCornerShape(8.dp)),
        ),
        shape = ButtonDefaults.shape(RoundedCornerShape(8.dp)),
    ) {
        if (icon) {
            Icon(
                imageVector = Icons.Filled.PlayArrow,
                contentDescription = null,
                modifier = Modifier.size(18.dp),
            )
            Spacer(Modifier.width(6.dp))
        }
        Text(text = text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: Boolean = false,
) {
    Button(
        onClick = onClick,
        modifier = modifier,
        colors = ButtonDefaults.colors(
            containerColor = SurfaceRaised,
            contentColor = Color.White,
            focusedContainerColor = Color(0xFFEDEDED),
            focusedContentColor = Color(0xFF141414),
        ),
        border = ButtonDefaults.border(
            border = Border(BorderStroke(1.dp, Divider), shape = RoundedCornerShape(8.dp)),
            focusedBorder = Border(BorderStroke(2.dp, Color.White), shape = RoundedCornerShape(8.dp)),
        ),
        shape = ButtonDefaults.shape(RoundedCornerShape(8.dp)),
    ) {
        if (icon) {
            Icon(
                imageVector = Icons.Filled.PlayArrow,
                contentDescription = null,
                modifier = Modifier.size(18.dp),
            )
            Spacer(Modifier.width(6.dp))
        }
        Text(text = text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
    }
}

/** 线路/分类/集数选择片。 */
@Composable
fun ChoiceChip(
    text: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    minWidth: Int = 0,
) {
    val shape = RoundedCornerShape(8.dp)
    Surface(
        onClick = onClick,
        modifier = modifier,
        shape = androidx.tv.material3.ClickableSurfaceDefaults.shape(shape),
        colors = androidx.tv.material3.ClickableSurfaceDefaults.colors(
            containerColor = if (selected) Accent else SurfaceRaised,
            contentColor = Color.White,
            focusedContainerColor = Color.White,
            focusedContentColor = Color(0xFF151515),
        ),
        border = androidx.tv.material3.ClickableSurfaceDefaults.border(
            border = Border(BorderStroke(1.dp, if (selected) Accent else Divider), shape = shape),
            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = shape),
        ),
        scale = androidx.tv.material3.ClickableSurfaceDefaults.scale(focusedScale = 1.04f),
    ) {
        Box(
            modifier = Modifier
                .height(40.dp)
                .then(if (minWidth > 0) Modifier.width(minWidth.dp) else Modifier)
                .padding(horizontal = 16.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = text,
                fontSize = 14.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun LoadingPanel(text: String = "加载中…") {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            LoadingSpinner()
            Spacer(Modifier.height(16.dp))
            Text(text = text, color = TextDim, fontSize = 15.sp)
        }
    }
}

@Composable
fun LoadingSpinner(modifier: Modifier = Modifier.size(40.dp)) {
    val transition = rememberInfiniteTransition(label = "loading")
    val angle by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(900, easing = LinearEasing)),
        label = "angle",
    )
    Canvas(modifier = modifier.rotate(angle)) {
        drawArc(
            color = Accent,
            startAngle = 0f,
            sweepAngle = 280f,
            useCenter = false,
            topLeft = androidx.compose.ui.geometry.Offset.Zero,
            size = Size(size.width, size.height),
            style = Stroke(width = 3.dp.toPx()),
        )
    }
}

@Composable
fun ErrorPanel(
    message: String,
    onRetry: () -> Unit,
    onSettings: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Box(modifier = modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
            modifier = Modifier.width(560.dp),
        ) {
            Text(
                text = "加载失败",
                color = Color.White,
                fontSize = 24.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = message,
                color = TextDim,
                fontSize = 15.sp,
                maxLines = 3,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                PrimaryButton(text = "重试", onClick = onRetry)
                SecondaryButton(text = "服务器设置", onClick = onSettings)
            }
        }
    }
}

@Composable
fun EmptyPanel(message: String) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Text(text = message, color = TextDim, fontSize = 16.sp)
    }
}

fun formatTime(milliseconds: Long): String {
    val totalSeconds = (milliseconds / 1000).coerceAtLeast(0)
    val hours = totalSeconds / 3600
    val minutes = (totalSeconds % 3600) / 60
    val seconds = totalSeconds % 60
    return if (hours > 0) {
        String.format(Locale.US, "%d:%02d:%02d", hours, minutes, seconds)
    } else {
        String.format(Locale.US, "%02d:%02d", minutes, seconds)
    }
}

fun progressFraction(positionMs: Long, durationMs: Long): Float? {
    if (durationMs <= 0) return null
    return (positionMs.toFloat() / durationMs.toFloat()).coerceIn(0f, 1f)
}

fun WatchRecord.summary(): String {
    val percent = progressFraction(positionMs, durationMs)
    return if (percent != null) {
        "${episodeName.ifBlank { "第1集" }} · 已看 ${(percent * 100).toInt()}% · ${formatTime(positionMs)}"
    } else {
        episodeName.ifBlank { "第1集" }
    }
}

private val HTML_TAG = Regex("<[^>]*>")
private val SPACES = Regex("[\\s\\u00A0]+")

fun stripHtml(text: String): String = SPACES.replace(
    HTML_TAG.replace(text, " ")
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&ldquo;", "“")
        .replace("&rdquo;", "”"),
    " ",
).trim()

@Composable
fun SettingsHintButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    androidx.tv.material3.IconButton(onClick = onClick, modifier = modifier.size(40.dp)) {
        Icon(
            imageVector = Icons.Filled.Settings,
            contentDescription = "设置",
            tint = TextDim,
        )
    }
}

@Composable
fun RetryIconButton(onClick: () -> Unit) {
    androidx.tv.material3.IconButton(onClick = onClick) {
        Icon(imageVector = Icons.Filled.Refresh, contentDescription = "刷新", tint = TextDim)
    }
}

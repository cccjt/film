package com.film.tv.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusRestorer
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Icon
import androidx.tv.material3.Text
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import coil.compose.AsyncImage
import com.film.tv.data.ApiClient
import com.film.tv.data.ApiException
import com.film.tv.data.Store
import com.film.tv.data.buildPlayLines
import com.film.tv.data.toStub
import java.util.Locale

@Composable
fun DetailScreen(
    api: ApiClient,
    store: Store,
    movieId: String,
    onBack: () -> Unit,
    onPlay: (lineIndex: Int, episodeIndex: Int, useSaved: Boolean) -> Unit,
    onOpenSettings: () -> Unit,
) {
    var movie by remember { mutableStateOf(api.cachedDetail(movieId)) }
    var loading by remember { mutableStateOf(movie == null) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadToken by remember { mutableStateOf(0) }
    var lineIndex by remember { mutableIntStateOf(0) }
    var isFavorite by remember { mutableStateOf(store.isFavorite(movieId)) }

    val playFocus = remember { FocusRequester() }

    LaunchedEffect(movieId, reloadToken) {
        loading = true
        error = null
        try {
            movie = api.detail(movieId)
        } catch (e: ApiException) {
            if (e.code == 404) {
                api.forgetDetail(movieId)
                store.removeHistory(movieId)
                store.removeFavorite(movieId)
                isFavorite = false
                error = "该影片已不存在，已从本地记录移除"
            } else {
                error = e.message ?: "加载失败"
            }
        } catch (e: Exception) {
            error = e.message ?: "加载失败"
        } finally {
            loading = false
        }
    }

    val lines = remember(movie) { movie?.buildPlayLines().orEmpty() }
    val saved = remember(movieId, reloadToken, loading) { store.progressFor(movieId) }

    LaunchedEffect(lines) {
        if (lines.isNotEmpty()) {
            val record = store.progressFor(movieId)
            if (record != null) {
                val index = lines.indexOfFirst { it.name == record.lineName }
                lineIndex = if (index >= 0) index else record.lineIndex.coerceIn(0, lines.lastIndex)
            }
        }
    }

    LaunchedEffect(movie, loading) {
        if (!loading && movie != null) {
            kotlinx.coroutines.delay(150)
            runCatching { playFocus.requestFocus() }
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(Ink)) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(60.dp)
                .padding(horizontal = 32.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            androidx.tv.material3.IconButton(onClick = onBack) {
                Icon(
                    imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = "返回",
                    tint = TextDim,
                )
            }
            Spacer(Modifier.width(6.dp))
            Text(
                text = movie?.title ?: "影片详情",
                color = Color.White,
                fontSize = 20.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }

        when {
            loading -> LoadingPanel("正在加载影片详情…")
            error != null || movie == null -> ErrorPanel(
                message = error ?: "影片不存在",
                onRetry = { reloadToken++ },
                onSettings = onOpenSettings,
            )
            else -> {
                val current = movie
                if (current != null) {
                    DetailContent(
                        current = current,
                        lines = lines,
                        lineIndex = lineIndex,
                        saved = saved,
                        isFavorite = isFavorite,
                        playFocus = playFocus,
                        onLineChange = { lineIndex = it },
                        onToggleFavorite = {
                            isFavorite = store.toggleFavorite(current.toStub())
                        },
                        onPlay = onPlay,
                    )
                }
            }
        }
    }
}

@Composable
private fun DetailContent(
    current: com.film.tv.data.Movie,
    lines: List<com.film.tv.data.PlayLine>,
    lineIndex: Int,
    saved: com.film.tv.data.WatchRecord?,
    isFavorite: Boolean,
    playFocus: FocusRequester,
    onLineChange: (Int) -> Unit,
    onToggleFavorite: () -> Unit,
    onPlay: (lineIndex: Int, episodeIndex: Int, useSaved: Boolean) -> Unit,
) {
    val episodes = lines.getOrNull(lineIndex)?.episodes.orEmpty()
    val resume = saved?.takeIf {
        it.lineName == lines.getOrNull(lineIndex)?.name &&
            it.episodeIndex in episodes.indices &&
            !(it.durationMs > 0 && it.positionMs >= it.durationMs * 0.95)
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 40.dp),
    ) {
        Box(
            modifier = Modifier
                .width(190.dp)
                .height(285.dp)
                .background(Color(0xFF242424), RoundedCornerShape(10.dp)),
        ) {
            AsyncImage(
                model = current.coverImage,
                contentDescription = current.title,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            if (current.rating > 0) {
                Box(
                    modifier = Modifier
                        .padding(10.dp)
                        .background(Color(0xE6000000), RoundedCornerShape(6.dp))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                ) {
                    Text(
                        text = String.format(Locale.US, "%.1f", current.rating),
                        color = Accent,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
        }

        Spacer(Modifier.width(24.dp))

        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = current.title,
                color = Color.White,
                fontSize = 28.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(8.dp))
            val meta = listOfNotNull(
                current.year.takeIf { it.isNotBlank() && it != "0" },
                current.region.takeIf { it.isNotBlank() },
                current.category.takeIf { it.isNotBlank() },
                current.episodes.takeIf { it.isNotBlank() },
                current.language.joinToString(" / ").takeIf { it.isNotBlank() },
            ).joinToString("  ·  ")
            if (meta.isNotBlank()) {
                Text(
                    text = meta,
                    color = TextDim,
                    fontSize = 13.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(6.dp))
            }
            val actors = current.actors.joinToString(" / ")
            if (actors.isNotBlank()) {
                Text(
                    text = "主演：$actors",
                    color = TextDim,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(4.dp))
            }
            if (current.director.isNotBlank()) {
                Text(
                    text = "导演：${current.director}",
                    color = TextDim,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.height(8.dp))
            Text(
                text = stripHtml(current.description).ifBlank { "暂无简介" },
                color = Color(0xFFDDDDDD),
                fontSize = 13.sp,
                lineHeight = 19.sp,
                maxLines = 4,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(14.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                PrimaryButton(
                    text = if (resume != null) {
                        "继续观看 ${formatTime(resume.positionMs)}"
                    } else if (episodes.isNotEmpty()) {
                        "播放 ${episodes.first().name}"
                    } else {
                        "暂无播放地址"
                    },
                    onClick = {
                        if (episodes.isNotEmpty()) {
                            onPlay(lineIndex, resume?.episodeIndex ?: 0, resume != null)
                        }
                    },
                    modifier = if (episodes.isNotEmpty()) {
                        Modifier.focusRequester(playFocus)
                    } else {
                        Modifier
                    },
                    icon = true,
                )
                SecondaryButton(
                    text = if (isFavorite) "已收藏" else "收藏",
                    onClick = onToggleFavorite,
                )
            }
        }
    }

    Spacer(Modifier.height(8.dp))

    if (lines.size > 1) {
        LazyRow(
            modifier = Modifier.fillMaxWidth().focusRestorer(),
            contentPadding = PaddingValues(horizontal = 40.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(lines.size) { index ->
                val line = lines[index]
                ChoiceChip(
                    text = line.name,
                    selected = index == lineIndex,
                    onClick = { onLineChange(index) },
                )
            }
        }
    }

    Row(
        modifier = Modifier.padding(horizontal = 40.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = "选集",
            color = Color.White,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.width(8.dp))
        Text(
            text = "共 ${episodes.size} 集 · ${lines.getOrNull(lineIndex)?.name.orEmpty()}",
            color = TextDim,
            fontSize = 12.sp,
        )
    }

    if (episodes.isEmpty()) {
        Box(
            modifier = Modifier.fillMaxWidth().height(80.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(text = "暂无可播放集数", color = TextDim, fontSize = 14.sp)
        }
    } else {
        LazyVerticalGrid(
            columns = GridCells.Adaptive(minSize = 100.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(118.dp)
                .focusRestorer(),
            contentPadding = PaddingValues(horizontal = 40.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(episodes.size) { index ->
                val episode = episodes[index]
                ChoiceChip(
                    text = episode.name,
                    selected = resume?.episodeIndex == index,
                    onClick = { onPlay(lineIndex, index, false) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

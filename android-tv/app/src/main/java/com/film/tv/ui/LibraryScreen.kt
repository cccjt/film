package com.film.tv.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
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
import com.film.tv.data.MovieStub
import com.film.tv.data.Store
import com.film.tv.data.WatchRecord
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class LibraryMode { Favorites, History }

@Composable
fun LibraryScreen(
    mode: LibraryMode,
    store: Store,
    onBack: () -> Unit,
    onOpenDetail: (String) -> Unit,
    onPlay: (String) -> Unit,
) {
    var favorites by remember { mutableStateOf(store.favorites()) }
    var history by remember { mutableStateOf(store.history()) }
    var confirmClear by remember { mutableStateOf(false) }
    val firstActionFocus = remember { FocusRequester() }
    val cancelClearFocus = remember { FocusRequester() }

    LaunchedEffect(mode, favorites.size, history.size) {
        delay(80)
        runCatching { firstActionFocus.requestFocus() }
    }

    LaunchedEffect(confirmClear) {
        if (confirmClear) {
            delay(80)
            runCatching { cancelClearFocus.requestFocus() }
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(Ink)) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(76.dp)
                .padding(horizontal = 40.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            androidx.tv.material3.IconButton(onClick = onBack) {
                Icon(
                    imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = "返回",
                    tint = TextDim,
                )
            }
            Spacer(Modifier.width(8.dp))
            Text(
                text = if (mode == LibraryMode.Favorites) "我的收藏" else "播放历史",
                color = Color.White,
                fontSize = 24.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.width(12.dp))
            Text(
                text = if (mode == LibraryMode.Favorites) "${favorites.size} 部" else "${history.size} 条",
                color = TextDim,
                fontSize = 13.sp,
            )
            Spacer(Modifier.weight(1f))
            val hasItems = if (mode == LibraryMode.Favorites) favorites.isNotEmpty() else history.isNotEmpty()
            if (hasItems) {
                SecondaryButton(
                    text = if (mode == LibraryMode.Favorites) "清空收藏" else "清空历史",
                    onClick = { confirmClear = true },
                )
            }
        }

        when {
            mode == LibraryMode.Favorites && favorites.isEmpty() ->
                EmptyPanel("还没有收藏，去影片详情页点个收藏吧")
            mode == LibraryMode.History && history.isEmpty() ->
                EmptyPanel("还没有播放记录，看过的影片会出现在这里")
            else -> {
                LazyColumn(
                    modifier = Modifier.fillMaxSize().focusRestorer(),
                    contentPadding = PaddingValues(start = 48.dp, end = 48.dp, bottom = 40.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    if (mode == LibraryMode.Favorites) {
                        items(favorites, key = { it.id }) { stub ->
                            FavoriteRow(
                                stub = stub,
                                onOpenDetail = { onOpenDetail(stub.id) },
                                onPlay = { onPlay(stub.id) },
                                onRemove = {
                                    store.removeFavorite(stub.id)
                                    favorites = store.favorites()
                                },
                                focusRequester = if (stub == favorites.first()) firstActionFocus else null,
                            )
                        }
                    } else {
                        items(history, key = { it.movie.id }) { record ->
                            HistoryRow(
                                record = record,
                                onOpenDetail = { onOpenDetail(record.movie.id) },
                                onPlay = { onPlay(record.movie.id) },
                                onRemove = {
                                    store.removeHistory(record.movie.id)
                                    history = store.history()
                                },
                                focusRequester = if (record == history.first()) firstActionFocus else null,
                            )
                        }
                    }
                }
            }
        }
    }

    if (confirmClear) {
        Box(
            modifier = Modifier.fillMaxSize().background(Color(0xD9000000)),
            contentAlignment = Alignment.Center,
        ) {
            Column(
                modifier = Modifier
                    .width(460.dp)
                    .background(Color(0xFF1B1B1B), RoundedCornerShape(14.dp))
                    .padding(28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = if (mode == LibraryMode.Favorites) "确定清空全部收藏？" else "确定清空全部播放历史？",
                    color = Color.White,
                    fontSize = 20.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(22.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    SecondaryButton(
                        text = "取消",
                        onClick = { confirmClear = false },
                        modifier = Modifier.focusRequester(cancelClearFocus),
                    )
                    PrimaryButton(
                        text = "清空",
                        onClick = {
                            if (mode == LibraryMode.Favorites) {
                                store.clearFavorites()
                                favorites = emptyList()
                            } else {
                                store.clearHistory()
                                history = emptyList()
                            }
                            confirmClear = false
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun FavoriteRow(
    stub: MovieStub,
    onOpenDetail: () -> Unit,
    onPlay: () -> Unit,
    onRemove: () -> Unit,
    focusRequester: FocusRequester?,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(SurfaceDark, RoundedCornerShape(12.dp))
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Thumb(url = stub.coverImage, title = stub.title)
        Spacer(Modifier.width(18.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = stub.title,
                color = Color.White,
                fontSize = 18.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(4.dp))
            val meta = listOfNotNull(
                stub.year.takeIf { it.isNotBlank() && it != "0" },
                stub.category.takeIf { it.isNotBlank() },
                if (stub.rating > 0) String.format(Locale.US, "评分 %.1f", stub.rating) else null,
            ).joinToString(" · ")
            Text(text = meta, color = TextDim, fontSize = 13.sp)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton(
                text = "播放",
                onClick = onPlay,
                modifier = focusRequester?.let { Modifier.focusRequester(it) } ?: Modifier,
            )
            SecondaryButton(text = "详情", onClick = onOpenDetail)
            SecondaryButton(text = "移除", onClick = onRemove)
        }
    }
}

@Composable
private fun HistoryRow(
    record: WatchRecord,
    onOpenDetail: () -> Unit,
    onPlay: () -> Unit,
    onRemove: () -> Unit,
    focusRequester: FocusRequester?,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(SurfaceDark, RoundedCornerShape(12.dp))
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Thumb(url = record.movie.coverImage, title = record.movie.title)
        Spacer(Modifier.width(18.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = record.movie.title,
                color = Color.White,
                fontSize = 18.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(4.dp))
            Text(text = record.summary(), color = TextDim, fontSize = 13.sp)
            Spacer(Modifier.height(6.dp))
            Box(
                modifier = Modifier
                    .fillMaxWidth(0.5f)
                    .height(3.dp)
                    .background(Color(0xFF333333), RoundedCornerShape(2.dp)),
            ) {
                val fraction = progressFraction(record.positionMs, record.durationMs) ?: 0f
                Box(
                    modifier = Modifier
                        .fillMaxWidth(fraction)
                        .height(3.dp)
                        .background(Accent, RoundedCornerShape(2.dp)),
                )
            }
            Spacer(Modifier.height(4.dp))
            Text(
                text = "上次观看：" + SimpleDateFormat("MM-dd HH:mm", Locale.CHINA)
                    .format(Date(record.updatedAt)),
                color = Color(0xFF777777),
                fontSize = 12.sp,
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton(
                text = "继续播放",
                onClick = onPlay,
                modifier = focusRequester?.let { Modifier.focusRequester(it) } ?: Modifier,
                icon = true,
            )
            SecondaryButton(text = "详情", onClick = onOpenDetail)
            SecondaryButton(text = "移除", onClick = onRemove)
        }
    }
}

@Composable
private fun Thumb(url: String, title: String) {
    Box(
        modifier = Modifier
            .width(76.dp)
            .aspectRatio(2f / 3f)
            .background(Color(0xFF262626), RoundedCornerShape(8.dp)),
    ) {
        AsyncImage(
            model = url,
            contentDescription = title,
            contentScale = ContentScale.Crop,
            modifier = Modifier.fillMaxSize(),
        )
    }
}

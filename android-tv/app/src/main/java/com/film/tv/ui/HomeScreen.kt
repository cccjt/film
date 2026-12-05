package com.film.tv.ui

import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Border
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.tv.material3.Icon
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.Surface
import androidx.tv.material3.Text
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import com.film.tv.data.ApiClient
import com.film.tv.data.Category
import com.film.tv.data.Movie
import com.film.tv.data.Store
import com.film.tv.data.WatchRecord
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import java.util.Locale

private val FALLBACK_CATEGORIES = listOf(
    Category("电影", "电影", "", emptyList(), 0),
    Category("电视剧", "电视剧", "", emptyList(), 0),
    Category("动漫", "动漫", "", emptyList(), 0),
    Category("综艺", "综艺", "", emptyList(), 0),
    Category("纪录片", "纪录片", "", emptyList(), 0),
)

@Composable
fun HomeScreen(
    api: ApiClient,
    store: Store,
    onOpenCategory: (Category) -> Unit,
    onOpenDetail: (String) -> Unit,
    onPlayHistory: (WatchRecord) -> Unit,
    onOpenSearch: () -> Unit,
    onOpenFavorites: () -> Unit,
    onOpenHistory: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    var categories by remember { mutableStateOf<List<Category>>(emptyList()) }
    var rows by remember { mutableStateOf<List<Pair<Category, List<Movie>>>>(emptyList()) }
    var total by remember { mutableStateOf(0) }
    var today by remember { mutableStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadToken by remember { mutableStateOf(0) }

    val history = remember(reloadToken) { store.history() }
    val favorites = remember(reloadToken) { store.favorites() }

    val firstFocus = remember { FocusRequester() }
    var focusRequested by remember { mutableStateOf(false) }

    LaunchedEffect(reloadToken) {
        loading = true
        error = null
        try {
            val fetched = api.categories().ifEmpty { FALLBACK_CATEGORIES }
            categories = fetched
            val stats = runCatching { api.stats() }.getOrNull()
            if (stats != null) {
                total = stats.total
                today = stats.todayUpdate
            }
            rows = coroutineScope {
                fetched.map { category ->
                    async {
                        category to runCatching {
                            api.videos(
                                category = category.typeName,
                                pageSize = 18,
                                sort = "updateTime",
                            ).list
                        }.getOrDefault(emptyList())
                    }
                }.awaitAll()
            }.filter { it.second.isNotEmpty() }
        } catch (e: Exception) {
            error = e.message ?: "加载失败"
        } finally {
            loading = false
        }
    }

    LaunchedEffect(loading, history, favorites, rows) {
        if (!loading && !focusRequested) {
            repeat(10) {
                if (runCatching { firstFocus.requestFocus() }.isSuccess) {
                    focusRequested = true
                    return@LaunchedEffect
                }
                delay(120)
            }
            focusRequested = true
        }
    }

    Row(modifier = Modifier.fillMaxSize().background(Ink)) {
        Sidebar(
            categories = categories,
            onOpenCategory = onOpenCategory,
            onOpenSearch = onOpenSearch,
            onOpenFavorites = onOpenFavorites,
            onOpenHistory = onOpenHistory,
            onOpenSettings = onOpenSettings,
        )

        Column(modifier = Modifier.weight(1f).fillMaxSize()) {
            HomeHeader(
                total = total,
                today = today,
                onOpenSearch = onOpenSearch,
                onOpenSettings = onOpenSettings,
            )

            when {
                loading -> LoadingPanel("正在加载影片…")
                error != null -> ErrorPanel(
                    message = error.orEmpty(),
                    onRetry = { reloadToken++ },
                    onSettings = onOpenSettings,
                )
                else -> HomeContent(
                    history = history,
                    favorites = favorites,
                    rows = rows,
                    firstFocus = firstFocus,
                    onOpenDetail = onOpenDetail,
                    onPlayHistory = onPlayHistory,
                    onOpenCategory = onOpenCategory,
                )
            }
        }
    }
}

@Composable
private fun Sidebar(
    categories: List<Category>,
    onOpenCategory: (Category) -> Unit,
    onOpenSearch: () -> Unit,
    onOpenFavorites: () -> Unit,
    onOpenHistory: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    LazyColumn(
        modifier = Modifier
            .width(208.dp)
            .fillMaxSize()
            .background(Color(0xFF121212))
            .focusRestorer(),
        contentPadding = PaddingValues(top = 24.dp, bottom = 24.dp),
    ) {
        item {
            Row(
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .size(32.dp)
                        .background(Accent, CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        imageVector = Icons.Filled.PlayArrow,
                        contentDescription = null,
                        tint = Color.White,
                        modifier = Modifier.size(20.dp),
                    )
                }
                Spacer(Modifier.width(10.dp))
                Text(
                    text = "高分电影",
                    color = Color.White,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            Spacer(Modifier.height(20.dp))
        }

        item { SidebarItem("首页", selected = true, onClick = { }) }
        item { SidebarItem("搜索", selected = false, onClick = onOpenSearch) }
        item { SidebarItem("我的收藏", selected = false, onClick = onOpenFavorites) }
        item { SidebarItem("播放历史", selected = false, onClick = onOpenHistory) }
        item { SidebarItem("设置", selected = false, onClick = onOpenSettings) }

        item {
            Spacer(Modifier.height(16.dp))
            Box(
                modifier = Modifier
                    .padding(horizontal = 20.dp)
                    .fillMaxWidth()
                    .height(1.dp)
                    .background(Divider),
            )
            Text(
                text = "分类",
                modifier = Modifier.padding(start = 22.dp, top = 16.dp, bottom = 6.dp),
                color = TextDim,
                fontSize = 12.sp,
            )
        }

        items(categories) { category ->
            SidebarItem(
                label = category.typeName,
                selected = false,
                badge = category.count.takeIf { it > 0 }?.toString(),
                onClick = { onOpenCategory(category) },
            )
        }
    }
}

@Composable
private fun SidebarItem(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    badge: String? = null,
) {
    val shape = RoundedCornerShape(8.dp)
    Surface(
        onClick = onClick,
        modifier = Modifier.padding(horizontal = 12.dp, vertical = 2.dp),
        shape = ClickableSurfaceDefaults.shape(shape),
        colors = ClickableSurfaceDefaults.colors(
            containerColor = if (selected) Color(0xFF2A1808) else Color.Transparent,
            contentColor = if (selected) Accent else Color(0xFFE6E6E6),
            focusedContainerColor = Color(0xFFEDEDED),
            focusedContentColor = Color(0xFF161616),
        ),
        border = ClickableSurfaceDefaults.border(
            border = Border(BorderStroke(width = 0.dp, color = Color.Transparent), shape = shape),
            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = shape),
        ),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.01f),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(46.dp)
                .padding(horizontal = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(width = 3.dp, height = 18.dp)
                    .background(if (selected) Accent else Color.Transparent, RoundedCornerShape(2.dp)),
            )
            Spacer(Modifier.width(12.dp))
            Text(
                text = label,
                modifier = Modifier.weight(1f),
                fontSize = 15.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (!badge.isNullOrBlank()) {
                Text(text = badge, color = TextDim, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun HomeHeader(
    total: Int,
    today: Int,
    onOpenSearch: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(72.dp)
            .padding(horizontal = 32.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SearchEntry(onClick = onOpenSearch, modifier = Modifier.width(280.dp))
        Spacer(Modifier.weight(1f))
        if (total > 0) {
            Text(
                text = "共 ${String.format(Locale.US, "%,d", total)} · 今日更新 ${String.format(Locale.US, "%,d", today)}",
                color = TextDim,
                fontSize = 13.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.width(14.dp))
        androidx.tv.material3.IconButton(onClick = onOpenSettings) {
            Icon(
                imageVector = Icons.Filled.Settings,
                contentDescription = "设置",
                tint = TextDim,
            )
        }
    }
}

@Composable
private fun SearchEntry(onClick: () -> Unit, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(22.dp)
    Surface(
        onClick = onClick,
        modifier = modifier,
        shape = ClickableSurfaceDefaults.shape(shape),
        colors = ClickableSurfaceDefaults.colors(
            containerColor = Color(0xFF1C1C1C),
            contentColor = Color(0xFF9A9A9A),
            focusedContainerColor = Color(0xFFEFEFEF),
            focusedContentColor = Color(0xFF151515),
        ),
        border = ClickableSurfaceDefaults.border(
            border = Border(BorderStroke(1.dp, Divider), shape = shape),
            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = shape),
        ),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.01f),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(44.dp)
                .padding(horizontal = 18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                imageVector = Icons.Filled.Search,
                contentDescription = null,
                tint = TextDim,
                modifier = Modifier.size(20.dp),
            )
            Spacer(Modifier.width(10.dp))
            Text(text = "搜索电影、电视剧、动漫…", fontSize = 14.sp)
        }
    }
}

@Composable
private fun HomeContent(
    history: List<WatchRecord>,
    favorites: List<com.film.tv.data.MovieStub>,
    rows: List<Pair<Category, List<Movie>>>,
    firstFocus: FocusRequester,
    onOpenDetail: (String) -> Unit,
    onPlayHistory: (WatchRecord) -> Unit,
    onOpenCategory: (Category) -> Unit,
) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(bottom = 48.dp),
    ) {
        if (history.isNotEmpty()) {
            item {
                SectionTitle("继续观看", "从上次看到的位置继续")
                LazyRow(
                    modifier = Modifier.focusRestorer(),
                    contentPadding = PaddingValues(horizontal = 32.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(18.dp),
                ) {
                    items(history, key = { it.movie.id }) { record ->
                        val movie = Movie(
                            id = record.movie.id,
                            title = record.movie.title,
                            description = "",
                            coverImage = record.movie.coverImage,
                            category = record.movie.category,
                            tags = emptyList(),
                            episodes = "",
                            year = record.movie.year,
                            region = "",
                            language = emptyList(),
                            director = "",
                            actors = emptyList(),
                            rating = record.movie.rating,
                            playUrl = "",
                            playSources = emptyList(),
                            createTime = "",
                        )
                        PosterCard(
                            movie = movie,
                            imageUrl = record.movie.coverImage,
                            progress = progressFraction(record.positionMs, record.durationMs),
                            onClick = { onPlayHistory(record) },
                            modifier = if (record == history.first()) {
                                Modifier.focusRequester(firstFocus)
                            } else {
                                Modifier
                            },
                        )
                    }
                }
                Spacer(Modifier.height(12.dp))
            }
        }

        if (favorites.isNotEmpty()) {
            item {
                SectionTitle("我的收藏", "${favorites.size} 部")
                LazyRow(
                    modifier = Modifier.focusRestorer(),
                    contentPadding = PaddingValues(horizontal = 32.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(18.dp),
                ) {
                    items(favorites, key = { it.id }) { stub ->
                        val movie = Movie(
                            id = stub.id,
                            title = stub.title,
                            description = "",
                            coverImage = stub.coverImage,
                            category = stub.category,
                            tags = emptyList(),
                            episodes = "",
                            year = stub.year,
                            region = "",
                            language = emptyList(),
                            director = "",
                            actors = emptyList(),
                            rating = stub.rating,
                            playUrl = "",
                            playSources = emptyList(),
                            createTime = "",
                        )
                        PosterCard(
                            movie = movie,
                            imageUrl = stub.coverImage,
                            progress = null,
                            onClick = { onOpenDetail(stub.id) },
                            modifier = if (history.isEmpty() && stub == favorites.first()) {
                                Modifier.focusRequester(firstFocus)
                            } else {
                                Modifier
                            },
                        )
                    }
                }
                Spacer(Modifier.height(12.dp))
            }
        }

        items(rows, key = { it.first.typeId.ifBlank { it.first.typeName } }) { (category, movies) ->
            SectionTitle(category.typeName, "最近更新")
            LazyRow(
                modifier = Modifier.focusRestorer(),
                contentPadding = PaddingValues(horizontal = 48.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(18.dp),
            ) {
                items(movies, key = { it.id }) { movie ->
                    val isFirstRow = rows.firstOrNull()?.first?.typeName == category.typeName
                    PosterCard(
                        movie = movie,
                        imageUrl = movie.coverImage,
                        progress = null,
                        onClick = { onOpenDetail(movie.id) },
                        modifier = if (history.isEmpty() && favorites.isEmpty() && isFirstRow && movie == movies.first()) {
                            Modifier.focusRequester(firstFocus)
                        } else {
                            Modifier
                        },
                    )
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

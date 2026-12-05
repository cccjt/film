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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusRestorer
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Border
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.tv.material3.Icon
import androidx.tv.material3.Surface
import androidx.tv.material3.Text
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Search
import com.film.tv.data.ApiClient
import com.film.tv.data.Category
import com.film.tv.data.Movie
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.util.Locale

@Composable
fun BrowseScreen(
    api: ApiClient,
    title: String,
    category: Category?,
    searchMode: Boolean,
    onBack: () -> Unit,
    onOpenDetail: (String) -> Unit,
    onOpenSettings: () -> Unit,
) {
    var movies by remember { mutableStateOf<List<Movie>>(emptyList()) }
    var total by remember { mutableStateOf(0) }
    var pageLoaded by remember { mutableStateOf(0) }
    var loading by remember { mutableStateOf(false) }
    var loadingMore by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadToken by remember { mutableStateOf(0) }

    var query by remember { mutableStateOf("") }
    var submitted by remember { mutableStateOf("") }
    var typeName by remember { mutableStateOf<String?>(null) }

    val scope = rememberCoroutineScope()
    val gridState = rememberLazyGridState()
    val firstCardFocus = remember { FocusRequester() }
    var focusRequested by remember { mutableStateOf(false) }

    suspend fun loadFirstPage() {
        if (searchMode && submitted.isBlank()) {
            movies = emptyList()
            total = 0
            pageLoaded = 0
            loading = false
            error = null
            return
        }
        loading = true
        error = null
        try {
            val result = api.videos(
                category = category?.typeName,
                typeName = typeName,
                keyword = submitted.takeIf { it.isNotBlank() },
                page = 1,
                pageSize = 24,
            )
            movies = result.list
            total = result.total
            pageLoaded = 1
        } catch (e: Exception) {
            error = e.message ?: "加载失败"
        } finally {
            loading = false
        }
    }

    suspend fun loadMore() {
        if (loadingMore || loading || movies.size >= total) return
        loadingMore = true
        try {
            val result = api.videos(
                category = category?.typeName,
                typeName = typeName,
                keyword = submitted.takeIf { it.isNotBlank() },
                page = pageLoaded + 1,
                pageSize = 24,
            )
            if (result.list.isNotEmpty()) {
                movies = movies + result.list
                pageLoaded += 1
                total = result.total
            }
        } catch (_: Exception) {
            // 加载更多失败保持现有列表，用户可后退再试
        } finally {
            loadingMore = false
        }
    }

    LaunchedEffect(category?.typeName, typeName, submitted, reloadToken) {
        loadFirstPage()
        delay(100)
        if (movies.isNotEmpty()) runCatching { firstCardFocus.requestFocus() }
        focusRequested = true
    }

    LaunchedEffect(gridState, movies.size, total, loading) {
        snapshotFlow { gridState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: -1 }
            .collect { last ->
                if (last >= movies.size - 5 && movies.size < total && !loading) {
                    loadMore()
                }
            }
    }

    LaunchedEffect(movies.size, total) {
        if (movies.isNotEmpty() && !focusRequested) {
            delay(100)
            runCatching { firstCardFocus.requestFocus() }
            focusRequested = true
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
                text = title,
                color = Color.White,
                fontSize = 24.sp,
                fontWeight = FontWeight.SemiBold,
            )
            if (!loading && total > 0) {
                Spacer(Modifier.width(12.dp))
                Text(
                    text = "共 ${String.format(Locale.US, "%,d", total)} 部",
                    color = TextDim,
                    fontSize = 13.sp,
                )
            }
        }

        if (searchMode) {
            SearchBar(
                query = query,
                onQueryChange = { query = it },
                onSubmit = { submitted = query.trim() },
                onSettings = onOpenSettings,
            )
        }

        if (category != null && category.children.isNotEmpty()) {
            LazyRow(
                modifier = Modifier.fillMaxWidth().focusRestorer(),
                contentPadding = PaddingValues(horizontal = 48.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item {
                    ChoiceChip(
                        text = "全部",
                        selected = typeName == null,
                        onClick = { typeName = null },
                    )
                }
                items(category.children, key = { it.typeId.ifBlank { it.typeName } }) { child ->
                    ChoiceChip(
                        text = child.typeName,
                        selected = typeName == child.typeName,
                        onClick = { typeName = child.typeName },
                    )
                }
            }
        }

        Box(modifier = Modifier.fillMaxSize()) {
            when {
                loading -> LoadingPanel("正在加载…")
                error != null -> ErrorPanel(
                    message = error.orEmpty(),
                    onRetry = { reloadToken++ },
                    onSettings = onOpenSettings,
                )
                movies.isEmpty() -> EmptyPanel(
                    if (searchMode && submitted.isBlank()) "输入关键词开始搜索" else "没有找到相关影片",
                )
                else -> {
                    LazyVerticalGrid(
                        columns = GridCells.Adaptive(minSize = 140.dp),
                        state = gridState,
                        modifier = Modifier.fillMaxSize().focusRestorer(),
                        contentPadding = PaddingValues(start = 48.dp, end = 48.dp, top = 8.dp, bottom = 48.dp),
                        horizontalArrangement = Arrangement.spacedBy(18.dp),
                        verticalArrangement = Arrangement.spacedBy(20.dp),
                    ) {
                        items(movies, key = { it.id }) { movie ->
                            PosterCard(
                                movie = movie,
                                imageUrl = movie.coverImage,
                                progress = null,
                                onClick = { onOpenDetail(movie.id) },
                                modifier = if (movie == movies.first()) Modifier.focusRequester(firstCardFocus) else Modifier,
                                width = 156.dp,
                            )
                        }
                        if (loadingMore) {
                            item(span = { GridItemSpan(maxLineSpan) }) {
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(20.dp),
                                    horizontalArrangement = Arrangement.Center,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    LoadingSpinner(Modifier.size(26.dp))
                                    Spacer(Modifier.width(12.dp))
                                    Text(text = "加载更多…", color = TextDim, fontSize = 14.sp)
                                }
                            }
                        } else if (movies.size >= total && total > 0) {
                            item(span = { GridItemSpan(maxLineSpan) }) {
                                Box(modifier = Modifier.fillMaxWidth().padding(20.dp), contentAlignment = Alignment.Center) {
                                    Text(text = "已加载全部 $total 部", color = TextDim, fontSize = 13.sp)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SearchBar(
    query: String,
    onQueryChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onSettings: () -> Unit,
) {
    // 搜索框宽 560dp；TV 上按确定键先聚焦输入框，再弹系统输入法
    val textFocus = remember { FocusRequester() }
    val focusManager = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(10.dp)
    val focusManagerRef = focusManager

    LaunchedEffect(Unit) {
        delay(200)
        runCatching { textFocus.requestFocus() }
        keyboard?.show()
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 48.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Surface(
            onClick = {
                textFocus.requestFocus()
                keyboard?.show()
            },
            modifier = Modifier.width(620.dp),
            shape = ClickableSurfaceDefaults.shape(shape),
            colors = ClickableSurfaceDefaults.colors(
                containerColor = Color(0xFF1E1E1E),
                contentColor = Color.White,
                focusedContainerColor = Color(0xFF1E1E1E),
                focusedContentColor = Color.White,
            ),
            border = ClickableSurfaceDefaults.border(
                border = Border(BorderStroke(1.dp, if (focused) Accent else Divider), shape = shape),
                focusedBorder = Border(BorderStroke(2.dp, Accent), shape = shape),
            ),
            scale = ClickableSurfaceDefaults.scale(focusedScale = 1.0f),
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp)
                    .padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Filled.Search,
                    contentDescription = null,
                    tint = TextDim,
                    modifier = Modifier.size(20.dp),
                )
                Spacer(Modifier.width(10.dp))
                Box(modifier = Modifier.weight(1f)) {
                    if (query.isBlank()) {
                        Text(text = "输入片名或演员后按确定搜索", color = Color(0xFF7A7A7A), fontSize = 15.sp)
                    }
                    BasicTextField(
                        value = query,
                        onValueChange = onQueryChange,
                        singleLine = true,
                        textStyle = TextStyle(color = Color.White, fontSize = 16.sp),
                        cursorBrush = SolidColor(Accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                        keyboardActions = KeyboardActions(onSearch = { onSubmit() }),
                        modifier = Modifier
                            .fillMaxWidth()
                            .focusRequester(textFocus)
                            .onFocusChanged { focused = it.isFocused }
                            .onPreviewKeyEvent { event ->
                                if (event.type == KeyEventType.KeyUp &&
                                    (event.key == Key.Back || event.key == Key.Escape)
                                ) {
                                    focusManagerRef.clearFocus()
                                    true
                                } else if (event.type == KeyEventType.KeyDown &&
                                    (event.key == Key.Enter || event.key == Key.NumPadEnter)
                                ) {
                                    onSubmit()
                                    true
                                } else {
                                    false
                                }
                            },
                    )
                }
                Spacer(Modifier.width(8.dp))
                ChoiceChip(
                    text = "搜索",
                    selected = false,
                    onClick = onSubmit,
                    minWidth = 76,
                )
            }
        }
        Spacer(Modifier.width(16.dp))
        Text(
            text = "按遥控器方向键切换输入框与结果",
            color = Color(0xFF777777),
            fontSize = 12.sp,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

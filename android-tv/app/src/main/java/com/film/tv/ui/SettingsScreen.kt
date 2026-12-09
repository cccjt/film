package com.film.tv.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Border
import androidx.tv.material3.ClickableSurfaceDefaults
import androidx.tv.material3.Icon
import androidx.tv.material3.Surface
import androidx.tv.material3.Text
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import com.film.tv.BuildConfig
import com.film.tv.data.ApiClient
import com.film.tv.data.Store
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun SettingsScreen(
    api: ApiClient,
    store: Store,
    onBack: () -> Unit,
    onSaved: () -> Unit,
) {
    var url by remember { mutableStateOf(store.baseUrl) }
    var status by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val fieldFocus = remember { FocusRequester() }
    val saveFocus = remember { FocusRequester() }

    LaunchedEffect(Unit) {
        delay(120)
        runCatching { saveFocus.requestFocus() }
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
                text = "设置",
                color = Color.White,
                fontSize = 24.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(start = 56.dp, end = 56.dp, bottom = 24.dp),
        ) {
            Text(text = "服务器地址", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "默认地址由 android-tv/local.properties 配置；如需内网或换服可在此修改",
                color = TextDim,
                fontSize = 13.sp,
            )
            Spacer(Modifier.height(14.dp))
            UrlField(
                value = url,
                onValueChange = { url = it },
                focusRequester = fieldFocus,
                onSubmit = { saveFocus.requestFocus() },
            )
            Spacer(Modifier.height(18.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                androidx.tv.material3.Button(
                    onClick = {
                        if (!busy) {
                            val normalized = Store.normalizeBaseUrl(url)
                            if (normalized.isEmpty()) {
                                status = "请输入服务器地址"
                                return@Button
                            }
                            busy = true
                            status = "正在连接…"
                            scope.launch {
                                store.baseUrl = normalized
                                url = normalized
                                try {
                                    api.ping()
                                    status = "连接成功"
                                    delay(400)
                                    onSaved()
                                } catch (e: Exception) {
                                    status = "连接失败：${e.message ?: "未知错误"}"
                                } finally {
                                    busy = false
                                }
                            }
                        }
                    },
                    modifier = Modifier.focusRequester(saveFocus),
                    colors = androidx.tv.material3.ButtonDefaults.colors(
                        containerColor = Accent,
                        contentColor = Color.White,
                        focusedContainerColor = Color.White,
                        focusedContentColor = Color(0xFF151515),
                    ),
                    shape = androidx.tv.material3.ButtonDefaults.shape(RoundedCornerShape(8.dp)),
                    border = androidx.tv.material3.ButtonDefaults.border(
                        border = Border(BorderStroke(1.dp, Color.Transparent), shape = RoundedCornerShape(8.dp)),
                        focusedBorder = Border(BorderStroke(2.dp, Accent), shape = RoundedCornerShape(8.dp)),
                    ),
                ) {
                    Text(text = if (busy) "连接中…" else "保存并连接", fontSize = 15.sp)
                }
                SecondaryButton(
                    text = "恢复默认地址",
                    onClick = {
                        url = BuildConfig.API_BASE_URL
                        store.resetBaseUrl()
                        status = "已恢复默认地址，记得点保存并连接"
                    },
                )
            }
            if (status != null) {
                Spacer(Modifier.height(10.dp))
                Text(text = status.orEmpty(), color = if (status?.contains("成功") == true) Color(0xFF7BD88F) else TextDim, fontSize = 13.sp)
            }

            Spacer(Modifier.height(36.dp))
            Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Divider))
            Spacer(Modifier.height(26.dp))

            Text(text = "本地数据", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "播放历史、续播进度与收藏只保存在本机，不会上传服务器",
                color = TextDim,
                fontSize = 13.sp,
            )
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                SecondaryButton(
                    text = "清空播放历史",
                    onClick = {
                        store.clearHistory()
                        notice = "已清空播放历史"
                    },
                )
                SecondaryButton(
                    text = "清空收藏",
                    onClick = {
                        store.clearFavorites()
                        notice = "已清空收藏"
                    },
                )
            }
            if (notice != null) {
                Spacer(Modifier.height(10.dp))
                Text(text = notice.orEmpty(), color = Color(0xFF7BD88F), fontSize = 13.sp)
            }

            Spacer(Modifier.height(36.dp))
            Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Divider))
            Spacer(Modifier.height(20.dp))
            Text(text = "版本", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Medium)
            Spacer(Modifier.height(6.dp))
            Text(
                text = "高分电影 TV ${BuildConfig.VERSION_NAME}",
                color = TextDim,
                fontSize = 13.sp,
            )
        }
    }
}

@Composable
private fun UrlField(
    value: String,
    onValueChange: (String) -> Unit,
    focusRequester: FocusRequester,
    onSubmit: () -> Unit,
) {
    val focusManager = LocalFocusManager.current
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(10.dp)

    Surface(
        onClick = { focusRequester.requestFocus() },
        modifier = Modifier.fillMaxWidth(),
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
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp)
                .padding(horizontal = 18.dp),
            contentAlignment = Alignment.CenterStart,
        ) {
            BasicTextField(
                value = value,
                onValueChange = onValueChange,
                singleLine = true,
                textStyle = TextStyle(color = Color.White, fontSize = 16.sp),
                cursorBrush = SolidColor(Accent),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { onSubmit() }),
                modifier = Modifier
                    .fillMaxWidth()
                    .focusRequester(focusRequester)
                    .onFocusChanged { focused = it.isFocused }
                    .onPreviewKeyEvent { event ->
                        if (event.type == KeyEventType.KeyUp &&
                            (event.key == Key.Back || event.key == Key.Escape)
                        ) {
                            focusManager.clearFocus()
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
    }
}

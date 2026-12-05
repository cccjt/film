package com.film.tv.ui

import android.app.Activity
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.focusable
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
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.focusRestorer
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.ui.compose.PlayerSurface
import androidx.tv.material3.Border
import androidx.tv.material3.Button
import androidx.tv.material3.ButtonDefaults
import androidx.tv.material3.Icon
import androidx.tv.material3.Text
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.PlayArrow
import com.film.tv.data.ApiClient
import com.film.tv.data.ApiException
import com.film.tv.data.Episode
import com.film.tv.data.Movie
import com.film.tv.data.PlayLine
import com.film.tv.data.Store
import com.film.tv.data.WatchRecord
import com.film.tv.data.buildPlayLines
import com.film.tv.data.toStub
import kotlinx.coroutines.delay
import java.util.Locale

private const val USER_AGENT =
    "Mozilla/5.0 (Linux; Android 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"

@Composable
fun PlaybackScreen(
    api: ApiClient,
    store: Store,
    movieId: String,
    initialLine: Int?,
    initialEpisode: Int?,
    useSaved: Boolean,
    onBack: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val context = LocalContext.current
    val player = remember {
        ExoPlayer.Builder(context)
            .setMediaSourceFactory(
                DefaultMediaSourceFactory(
                    DefaultDataSource.Factory(
                        context,
                        DefaultHttpDataSource.Factory()
                            .setUserAgent(USER_AGENT)
                            .setAllowCrossProtocolRedirects(true)
                            .setConnectTimeoutMs(15000)
                            .setReadTimeoutMs(20000),
                    ),
                ),
            )
            .build()
            .apply {
                setAudioAttributes(AudioAttributes.DEFAULT, true)
                setHandleAudioBecomingNoisy(true)
                playWhenReady = false
            }
    }

    var movie by remember { mutableStateOf<Movie?>(null) }
    var lines by remember { mutableStateOf<List<PlayLine>>(emptyList()) }
    var lineIndex by remember { mutableIntStateOf(0) }
    var episodeIndex by remember { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    var detailError by remember { mutableStateOf<String?>(null) }
    var reloadToken by remember { mutableStateOf(0) }

    var showResume by remember { mutableStateOf(false) }
    var resumePosition by remember { mutableLongStateOf(0L) }
    var controlsVisible by remember { mutableStateOf(true) }
    var showEpisodes by remember { mutableStateOf(false) }
    var overlayLineIndex by remember { mutableIntStateOf(0) }
    var playerError by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var endedHandled by remember { mutableStateOf(false) }
    var isPlaying by remember { mutableStateOf(false) }
    var positionMs by remember { mutableLongStateOf(0L) }
    var durationMs by remember { mutableLongStateOf(0L) }
    var interactionVersion by remember { mutableIntStateOf(0) }

    val rootFocus = remember { FocusRequester() }
    val playFocus = remember { FocusRequester() }
    val resumeFocus = remember { FocusRequester() }
    val firstEpisodeFocus = remember { FocusRequester() }
    val retryFocus = remember { FocusRequester() }

    fun currentLine(): PlayLine? = lines.getOrNull(lineIndex)
    fun currentEpisode(): Episode? = currentLine()?.episodes?.getOrNull(episodeIndex)

    fun persistProgress() {
        val m = movie ?: return
        val line = currentLine() ?: return
        val episode = currentEpisode() ?: return
        val duration = player.duration.takeIf { it > 0 && it != C.TIME_UNSET } ?: 0L
        store.saveProgress(
            WatchRecord(
                movie = m.toStub(),
                lineIndex = lineIndex,
                lineName = line.name,
                episodeIndex = episodeIndex,
                episodeName = episode.name,
                positionMs = player.currentPosition.coerceAtLeast(0),
                durationMs = duration,
                updatedAt = System.currentTimeMillis(),
            ),
        )
    }

    fun loadEpisode(line: Int, episode: Int, startMs: Long, autoPlay: Boolean) {
        val url = lines.getOrNull(line)?.episodes?.getOrNull(episode)?.url
        if (url.isNullOrBlank()) {
            playerError = "该集没有可用播放地址"
            return
        }
        playerError = null
        player.setMediaItem(MediaItem.fromUri(url))
        player.prepare()
        if (startMs > 0) player.seekTo(startMs)
        player.playWhenReady = autoPlay
        positionMs = startMs
        durationMs = 0
        isPlaying = autoPlay
    }

    fun shownNotice(text: String?) {
        notice = text
    }

    fun switchTo(line: Int, episode: Int, startMs: Long = 0, autoPlay: Boolean = true) {
        persistProgress()
        lineIndex = line
        episodeIndex = episode
        endedHandled = false
        shownNotice(null)
        loadEpisode(line, episode, startMs, autoPlay)
    }

    fun nextEpisode() {
        val line = currentLine() ?: return
        persistProgress()
        if (episodeIndex < line.episodes.lastIndex) {
            switchTo(lineIndex, episodeIndex + 1)
        } else {
            shownNotice("已经是最后一集")
        }
    }

    fun previousEpisode() {
        if (episodeIndex > 0) {
            switchTo(lineIndex, episodeIndex - 1)
        } else {
            shownNotice("已经是第一集")
        }
    }

    fun seekBy(deltaMs: Long) {
        val max = player.duration.takeIf { it > 0 && it != C.TIME_UNSET } ?: return
        player.seekTo((player.currentPosition + deltaMs).coerceIn(0, max))
        positionMs = player.currentPosition
    }

    fun togglePlay() {
        if (player.playbackState == Player.STATE_ENDED) {
            player.seekTo(0)
            endedHandled = false
            player.play()
        } else if (player.isPlaying) {
            player.pause()
            persistProgress()
        } else {
            player.play()
        }
        controlsVisible = true
    }

    fun completeCurrentEpisode() {
        val m = movie ?: return
        val line = currentLine() ?: return
        val episode = currentEpisode() ?: return
        val duration = player.currentPosition.coerceAtLeast(0)
        store.saveProgress(
            WatchRecord(
                movie = m.toStub(),
                lineIndex = lineIndex,
                lineName = line.name,
                episodeIndex = episodeIndex,
                episodeName = episode.name,
                positionMs = duration,
                durationMs = duration,
                updatedAt = System.currentTimeMillis(),
            ),
        )
    }

    fun handleEnded() {
        if (endedHandled) return
        endedHandled = true
        val line = currentLine() ?: return
        if (episodeIndex < line.episodes.lastIndex) {
            persistProgress()
            episodeIndex += 1
            endedHandled = false
            controlsVisible = false
            loadEpisode(lineIndex, episodeIndex, 0, true)
        } else {
            completeCurrentEpisode()
            player.pause()
            isPlaying = false
            controlsVisible = true
            shownNotice("已播放完最后一集")
        }
    }

    val endedState = rememberUpdatedState { handleEnded() }

    DisposableEffect(player) {
        val listener = object : Player.Listener {
            override fun onIsPlayingChanged(playing: Boolean) {
                isPlaying = playing
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED) endedState.value()
            }

            override fun onPlayerError(error: PlaybackException) {
                playerError = error.localizedMessage?.takeIf { it.isNotBlank() } ?: "播放失败，请重试"
                controlsVisible = true
            }
        }
        player.addListener(listener)
        onDispose {
            persistProgress()
            player.removeListener(listener)
            player.release()
        }
    }

    LaunchedEffect(movieId, reloadToken) {
        loading = true
        detailError = null
        try {
            val loaded = api.detail(movieId)
            movie = loaded
            val built = loaded.buildPlayLines()
            lines = built
            if (built.isEmpty()) {
                detailError = "该影片暂无可播放地址"
                return@LaunchedEffect
            }
            val saved = store.progressFor(movieId)
            var line = initialLine ?: 0
            var episode = initialEpisode ?: 0
            if (useSaved && saved != null) {
                val idx = built.indexOfFirst { it.name == saved.lineName }
                line = if (idx >= 0) idx else saved.lineIndex
                episode = saved.episodeIndex
            }
            line = line.coerceIn(0, built.lastIndex)
            episode = episode.coerceIn(0, built[line].episodes.lastIndex)
            lineIndex = line
            episodeIndex = episode
            overlayLineIndex = line

            val record = saved?.takeIf {
                it.lineName == built[line].name && it.episodeIndex == episode
            }
            val needResume = record != null &&
                record.positionMs > 5000 &&
                !(record.durationMs > 0 && record.positionMs >= record.durationMs * 0.95)
            if (needResume) {
                resumePosition = record?.positionMs ?: 0
                showResume = true
                controlsVisible = false
                loadEpisode(line, episode, 0, false)
            } else {
                loadEpisode(line, episode, 0, true)
            }
        } catch (e: ApiException) {
            if (e.code == 404) {
                api.forgetDetail(movieId)
                store.removeHistory(movieId)
                store.removeFavorite(movieId)
            }
            detailError = e.message ?: "加载失败"
        } catch (e: Exception) {
            detailError = e.message ?: "加载失败"
        } finally {
            loading = false
        }
    }

    LaunchedEffect(player) {
        while (true) {
            positionMs = player.currentPosition.coerceAtLeast(0)
            durationMs = player.duration.takeIf { it > 0 && it != C.TIME_UNSET } ?: 0
            isPlaying = player.isPlaying
            delay(500)
        }
    }

    LaunchedEffect(player, lineIndex, episodeIndex) {
        while (true) {
            delay(5000)
            if (player.isPlaying && !showResume) persistProgress()
        }
    }

    LaunchedEffect(notice) {
        if (notice != null) {
            delay(2600)
            shownNotice(null)
        }
    }

    LaunchedEffect(controlsVisible, isPlaying, interactionVersion, showEpisodes, showResume, playerError, loading) {
        if (controlsVisible && isPlaying && !showEpisodes && !showResume &&
            playerError == null && !loading
        ) {
            delay(5000)
            controlsVisible = false
        }
    }

    LaunchedEffect(controlsVisible, showResume, showEpisodes, loading, detailError, playerError) {
        if (loading) return@LaunchedEffect
        if (detailError != null || playerError != null) {
            delay(80)
            runCatching { retryFocus.requestFocus() }
            return@LaunchedEffect
        }
        if (showResume) {
            runCatching { resumeFocus.requestFocus() }
        } else if (showEpisodes) {
            delay(60)
            runCatching { firstEpisodeFocus.requestFocus() }
        } else if (controlsVisible) {
            runCatching { playFocus.requestFocus() }
        } else {
            runCatching { rootFocus.requestFocus() }
        }
    }

    LaunchedEffect(showEpisodes) {
        if (showEpisodes) overlayLineIndex = lineIndex
    }

    val activity = context as? Activity
    DisposableEffect(activity) {
        activity?.window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        onDispose {
            activity?.window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    BackHandler { onBack() }
    BackHandler(enabled = showResume) {
        showResume = false
        endedHandled = false
        player.playWhenReady = true
        controlsVisible = false
    }
    BackHandler(enabled = showEpisodes) { showEpisodes = false }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .focusRequester(rootFocus)
            .focusable()
            .onPreviewKeyEvent { event ->
                if (event.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                if (controlsVisible || showEpisodes) interactionVersion++
                // 选集面板 / 续播弹窗自己管理方向键，根层不能抢
                if (showResume || showEpisodes) return@onPreviewKeyEvent false
                when (event.key) {
                    Key.DirectionCenter, Key.Enter, Key.NumPadEnter -> {
                        if (!controlsVisible) {
                            controlsVisible = true
                            true
                        } else {
                            false
                        }
                    }
                    Key.DirectionLeft -> {
                        if (!controlsVisible) {
                            seekBy(-10_000)
                            true
                        } else {
                            false
                        }
                    }
                    Key.DirectionRight -> {
                        if (!controlsVisible) {
                            seekBy(10_000)
                            true
                        } else {
                            false
                        }
                    }
                    Key.DirectionUp -> {
                        if (!controlsVisible) {
                            showEpisodes = true
                            true
                        } else {
                            false
                        }
                    }
                    Key.DirectionDown -> {
                        if (!controlsVisible) {
                            controlsVisible = true
                            true
                        } else {
                            false
                        }
                    }
                    Key.MediaPlayPause -> {
                        togglePlay()
                        true
                    }
                    Key.MediaNext -> {
                        nextEpisode()
                        true
                    }
                    Key.MediaPrevious -> {
                        previousEpisode()
                        true
                    }
                    else -> false
                }
            },
    ) {
        PlayerSurface(
            player = player,
            modifier = Modifier.fillMaxSize(),
        )

        if (loading) {
            Box(modifier = Modifier.fillMaxSize().background(Color.Black), contentAlignment = Alignment.Center) {
                LoadingPanel("正在准备播放…")
            }
        }

        if (!loading && detailError == null && playerError == null) {
            PlayerControls(
                visible = controlsVisible && !showResume && !showEpisodes,
                movie = movie,
                line = currentLine(),
                episode = currentEpisode(),
                isPlaying = isPlaying,
                positionMs = positionMs,
                durationMs = durationMs,
                hasPrevious = episodeIndex > 0,
                hasNext = episodeIndex < (currentLine()?.episodes?.lastIndex ?: 0),
                onBack = onBack,
                onTogglePlay = ::togglePlay,
                onSeekBack = { seekBy(-10_000) },
                onSeekForward = { seekBy(10_000) },
                onPrevious = ::previousEpisode,
                onNext = ::nextEpisode,
                onEpisodes = {
                    showEpisodes = true
                    controlsVisible = false
                },
                playFocus = playFocus,
                onInteraction = { interactionVersion++ },
            )
        }

        if (notice != null) {
            Box(
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .padding(top = 96.dp)
                    .background(Color(0xE61A1A1A), RoundedCornerShape(10.dp))
                    .padding(horizontal = 22.dp, vertical = 12.dp),
            ) {
                Text(text = notice.orEmpty(), color = Color.White, fontSize = 15.sp)
            }
        }

        if (showResume) {
            ResumeDialog(
                positionMs = resumePosition,
                episodeName = currentEpisode()?.name.orEmpty(),
                onContinue = {
                    showResume = false
                    controlsVisible = false
                    player.seekTo(resumePosition)
                    player.playWhenReady = true
                },
                onRestart = {
                    showResume = false
                    controlsVisible = false
                    player.seekTo(0)
                    player.playWhenReady = true
                },
                focusRequester = resumeFocus,
            )
        }

        if (showEpisodes) {
            EpisodePanel(
                lines = lines,
                overlayLineIndex = overlayLineIndex,
                currentLineIndex = lineIndex,
                currentEpisodeIndex = episodeIndex,
                onLineChange = { overlayLineIndex = it },
                onEpisodeSelected = { index ->
                    showEpisodes = false
                    switchTo(overlayLineIndex, index)
                },
                onClose = { showEpisodes = false },
                firstEpisodeFocus = firstEpisodeFocus,
            )
        }

        if (detailError != null || playerError != null) {
            Box(
                modifier = Modifier.fillMaxSize().background(Color(0xEE000000)),
                contentAlignment = Alignment.Center,
            ) {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                    modifier = Modifier.width(600.dp),
                ) {
                    Text(
                        text = "播放失败",
                        color = Color.White,
                        fontSize = 24.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = detailError ?: playerError.orEmpty(),
                        color = TextDim,
                        fontSize = 15.sp,
                        maxLines = 3,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        PrimaryButton(
                            text = "重试",
                            onClick = {
                                playerError = null
                                if (detailError != null) {
                                    reloadToken++
                                } else {
                                    loadEpisode(lineIndex, episodeIndex, 0, true)
                                }
                            },
                            modifier = Modifier.focusRequester(retryFocus),
                        )
                        SecondaryButton(text = "返回", onClick = onBack)
                        SecondaryButton(text = "服务器设置", onClick = onOpenSettings)
                    }
                }
            }
        }
    }
}

@Composable
private fun PlayerControls(
    visible: Boolean,
    movie: Movie?,
    line: PlayLine?,
    episode: Episode?,
    isPlaying: Boolean,
    positionMs: Long,
    durationMs: Long,
    hasPrevious: Boolean,
    hasNext: Boolean,
    onBack: () -> Unit,
    onTogglePlay: () -> Unit,
    onSeekBack: () -> Unit,
    onSeekForward: () -> Unit,
    onPrevious: () -> Unit,
    onNext: () -> Unit,
    onEpisodes: () -> Unit,
    playFocus: FocusRequester,
    onInteraction: () -> Unit,
) {
    AnimatedVisibility(
        visible = visible,
        enter = fadeIn(),
        exit = fadeOut(),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .onFocusChanged { if (it.hasFocus) onInteraction() },
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(
                        Brush.verticalGradient(listOf(Color(0xCC000000), Color.Transparent)),
                    )
                    .padding(horizontal = 40.dp, vertical = 24.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                androidx.tv.material3.IconButton(onClick = onBack) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                        contentDescription = "返回",
                        tint = Color.White,
                    )
                }
                Spacer(Modifier.width(10.dp))
                Column {
                    Text(
                        text = movie?.title ?: "",
                        color = Color.White,
                        fontSize = 22.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    val subtitle = listOfNotNull(
                        episode?.name,
                        line?.name,
                    ).joinToString(" · ")
                    if (subtitle.isNotBlank()) {
                        Text(text = subtitle, color = TextDim, fontSize = 13.sp)
                    }
                }
            }

            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .background(
                        Brush.verticalGradient(listOf(Color.Transparent, Color(0xE6000000))),
                    )
                    .padding(horizontal = 48.dp, vertical = 28.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = formatTime(positionMs),
                        color = Color.White,
                        fontSize = 13.sp,
                        modifier = Modifier.width(78.dp),
                    )
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .padding(horizontal = 10.dp)
                            .height(4.dp)
                            .background(Color(0x55FFFFFF), RoundedCornerShape(2.dp)),
                    ) {
                        val fraction = if (durationMs > 0) {
                            (positionMs.toFloat() / durationMs).coerceIn(0f, 1f)
                        } else {
                            0f
                        }
                        Box(
                            modifier = Modifier
                                .fillMaxWidth(fraction)
                                .height(4.dp)
                                .background(Accent, RoundedCornerShape(2.dp)),
                        )
                    }
                    Text(
                        text = if (durationMs > 0) formatTime(durationMs) else "--:--",
                        color = TextDim,
                        fontSize = 13.sp,
                        modifier = Modifier.width(78.dp),
                    )
                }
                Spacer(Modifier.height(16.dp))
                Row(
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    ControlButton(text = "－10 秒", onClick = onSeekBack)
                    Button(
                        onClick = onTogglePlay,
                        modifier = Modifier.focusRequester(playFocus),
                        colors = ButtonDefaults.colors(
                            containerColor = Accent,
                            contentColor = Color.White,
                            focusedContainerColor = Color.White,
                            focusedContentColor = Color(0xFF151515),
                        ),
                        shape = ButtonDefaults.shape(RoundedCornerShape(8.dp)),
                        border = ButtonDefaults.border(
                            border = Border(BorderStroke(1.dp, Color.Transparent), shape = RoundedCornerShape(8.dp)),
                            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = RoundedCornerShape(8.dp)),
                        ),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.PlayArrow,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(Modifier.width(6.dp))
                        Text(
                            text = if (isPlaying) "暂停" else "播放",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                    ControlButton(text = "＋10 秒", onClick = onSeekForward)
                    ControlButton(text = "上一集", onClick = onPrevious, enabled = hasPrevious)
                    ControlButton(text = "下一集", onClick = onNext, enabled = hasNext)
                    ControlButton(text = "选集", onClick = onEpisodes)
                }
            }
        }
    }
}

@Composable
private fun ControlButton(
    text: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        colors = ButtonDefaults.colors(
            containerColor = Color(0xCC2A2A2A),
            contentColor = Color.White,
            focusedContainerColor = Color(0xFFEDEDED),
            focusedContentColor = Color(0xFF151515),
            disabledContainerColor = Color(0x331A1A1A),
            disabledContentColor = Color(0x66FFFFFF),
        ),
        shape = ButtonDefaults.shape(RoundedCornerShape(8.dp)),
        border = ButtonDefaults.border(
            border = Border(BorderStroke(1.dp, Color(0x55FFFFFF)), shape = RoundedCornerShape(8.dp)),
            focusedBorder = Border(BorderStroke(2.dp, Accent), shape = RoundedCornerShape(8.dp)),
        ),
    ) {
        Text(text = text, fontSize = 15.sp)
    }
}

@Composable
private fun ResumeDialog(
    positionMs: Long,
    episodeName: String,
    onContinue: () -> Unit,
    onRestart: () -> Unit,
    focusRequester: FocusRequester,
) {
    Box(
        modifier = Modifier.fillMaxSize().background(Color(0xD9000000)),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .width(540.dp)
                .background(Color(0xFF1B1B1B), RoundedCornerShape(16.dp))
                .border(1.dp, Color(0xFF3A3A3A), RoundedCornerShape(16.dp))
                .padding(32.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = "继续观看？",
                color = Color.White,
                fontSize = 24.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.height(12.dp))
            Text(
                text = "上次看到 ${formatTime(positionMs)}${if (episodeName.isBlank()) "" else "（$episodeName）"}",
                color = TextDim,
                fontSize = 15.sp,
            )
            Spacer(Modifier.height(24.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                Button(
                    onClick = onContinue,
                    modifier = Modifier.focusRequester(focusRequester),
                    colors = ButtonDefaults.colors(
                        containerColor = Accent,
                        contentColor = Color.White,
                        focusedContainerColor = Color.White,
                        focusedContentColor = Color(0xFF151515),
                    ),
                    shape = ButtonDefaults.shape(RoundedCornerShape(8.dp)),
                    border = ButtonDefaults.border(
                        border = Border(BorderStroke(1.dp, Color.Transparent), shape = RoundedCornerShape(8.dp)),
                        focusedBorder = Border(BorderStroke(2.dp, Accent), shape = RoundedCornerShape(8.dp)),
                    ),
                ) {
                    Text(text = "继续播放", fontSize = 15.sp)
                }
                ControlButton(text = "从头播放", onClick = onRestart)
            }
        }
    }
}

@Composable
private fun EpisodePanel(
    lines: List<PlayLine>,
    overlayLineIndex: Int,
    currentLineIndex: Int,
    currentEpisodeIndex: Int,
    onLineChange: (Int) -> Unit,
    onEpisodeSelected: (Int) -> Unit,
    onClose: () -> Unit,
    firstEpisodeFocus: FocusRequester,
) {
    val episodes = lines.getOrNull(overlayLineIndex)?.episodes.orEmpty()
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xF2000000))
            .padding(horizontal = 48.dp, vertical = 28.dp),
    ) {
        Column(modifier = Modifier.fillMaxSize()) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = "选集",
                    color = Color.White,
                    fontSize = 26.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.width(12.dp))
                Text(
                    text = "${lines.getOrNull(overlayLineIndex)?.name.orEmpty()} · 共 ${episodes.size} 集",
                    color = TextDim,
                    fontSize = 14.sp,
                    modifier = Modifier.weight(1f),
                )
                androidx.tv.material3.IconButton(onClick = onClose) {
                    Icon(
                        imageVector = Icons.Filled.Close,
                        contentDescription = "关闭",
                        tint = Color.White,
                    )
                }
            }

            if (lines.size > 1) {
                Spacer(Modifier.height(10.dp))
                LazyRow(
                    modifier = Modifier.fillMaxWidth().focusRestorer(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(lines.size) { index ->
                        val line = lines[index]
                        ChoiceChip(
                            text = line.name,
                            selected = index == overlayLineIndex,
                            onClick = { onLineChange(index) },
                        )
                    }
                }
            }

            Spacer(Modifier.height(20.dp))
            LazyVerticalGrid(
                columns = GridCells.Adaptive(minSize = 112.dp),
                modifier = Modifier.fillMaxSize().focusRestorer(),
                contentPadding = PaddingValues(bottom = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(episodes.size) { index ->
                    val selected = overlayLineIndex == currentLineIndex && index == currentEpisodeIndex
                    ChoiceChip(
                        text = episodes[index].name,
                        selected = selected,
                        onClick = { onEpisodeSelected(index) },
                        modifier = if (index == 0) {
                            Modifier.fillMaxWidth().focusRequester(firstEpisodeFocus)
                        } else {
                            Modifier.fillMaxWidth()
                        },
                    )
                }
            }
        }
    }
}

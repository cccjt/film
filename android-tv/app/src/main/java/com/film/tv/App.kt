package com.film.tv

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.tv.material3.MaterialTheme
import com.film.tv.data.ApiClient
import com.film.tv.data.Category
import com.film.tv.data.Store
import com.film.tv.ui.BrowseScreen
import com.film.tv.ui.DetailScreen
import com.film.tv.ui.HomeScreen
import com.film.tv.ui.LibraryMode
import com.film.tv.ui.LibraryScreen
import com.film.tv.ui.PlaybackScreen
import com.film.tv.ui.SettingsScreen

sealed interface Screen {
    data object Home : Screen
    data class CategoryScreen(val category: Category) : Screen
    data object Search : Screen
    data class Detail(val movieId: String) : Screen
    data class Player(
        val movieId: String,
        val lineIndex: Int?,
        val episodeIndex: Int?,
        val useSaved: Boolean,
    ) : Screen
    data object Favorites : Screen
    data object History : Screen
    data object Settings : Screen
}

@Composable
fun FilmTvApp() {
    val context = LocalContext.current
    val store = remember { Store(context.applicationContext) }
    val api = remember { ApiClient(store) }
    val backStack = remember { mutableStateListOf<Screen>(Screen.Home) }

    fun push(screen: Screen) {
        backStack.add(screen)
    }

    fun pop() {
        if (backStack.size > 1) backStack.removeAt(backStack.lastIndex)
    }

    BackHandler(enabled = backStack.size > 1) { pop() }

    Box(modifier = Modifier.fillMaxSize()) {
        when (val screen = backStack.last()) {
            Screen.Home -> HomeScreen(
                api = api,
                store = store,
                onOpenCategory = { push(Screen.CategoryScreen(it)) },
                onOpenDetail = { push(Screen.Detail(it)) },
                onPlayHistory = {
                    push(Screen.Player(it.movie.id, null, null, useSaved = true))
                },
                onOpenSearch = { push(Screen.Search) },
                onOpenFavorites = { push(Screen.Favorites) },
                onOpenHistory = { push(Screen.History) },
                onOpenSettings = { push(Screen.Settings) },
            )

            is Screen.CategoryScreen -> BrowseScreen(
                api = api,
                title = screen.category.typeName,
                category = screen.category,
                searchMode = false,
                onBack = { pop() },
                onOpenDetail = { push(Screen.Detail(it)) },
                onOpenSettings = { push(Screen.Settings) },
            )

            Screen.Search -> BrowseScreen(
                api = api,
                title = "搜索",
                category = null,
                searchMode = true,
                onBack = { pop() },
                onOpenDetail = { push(Screen.Detail(it)) },
                onOpenSettings = { push(Screen.Settings) },
            )

            is Screen.Detail -> DetailScreen(
                api = api,
                store = store,
                movieId = screen.movieId,
                onBack = { pop() },
                onPlay = { lineIndex, episodeIndex, useSaved ->
                    push(Screen.Player(screen.movieId, lineIndex, episodeIndex, useSaved))
                },
                onOpenSettings = { push(Screen.Settings) },
            )

            is Screen.Player -> PlaybackScreen(
                api = api,
                store = store,
                movieId = screen.movieId,
                initialLine = screen.lineIndex,
                initialEpisode = screen.episodeIndex,
                useSaved = screen.useSaved,
                onBack = { pop() },
                onOpenSettings = { push(Screen.Settings) },
            )

            Screen.Favorites -> LibraryScreen(
                mode = LibraryMode.Favorites,
                store = store,
                onBack = { pop() },
                onOpenDetail = { push(Screen.Detail(it)) },
                onPlay = { push(Screen.Player(it, null, null, useSaved = true)) },
            )

            Screen.History -> LibraryScreen(
                mode = LibraryMode.History,
                store = store,
                onBack = { pop() },
                onOpenDetail = { push(Screen.Detail(it)) },
                onPlay = { push(Screen.Player(it, null, null, useSaved = true)) },
            )

            Screen.Settings -> SettingsScreen(
                api = api,
                store = store,
                onBack = { pop() },
                onSaved = { pop() },
            )
        }
    }
}

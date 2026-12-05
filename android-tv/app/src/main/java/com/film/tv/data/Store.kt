package com.film.tv.data

import android.content.Context
import com.film.tv.BuildConfig
import org.json.JSONArray

/** 本地存储：服务器地址、播放历史/续播、收藏（只存本机，不上传服务端）。 */
class Store(context: Context) {

    private val prefs = context.applicationContext.getSharedPreferences("film_tv", Context.MODE_PRIVATE)

    var baseUrl: String
        @Synchronized get() = prefs.getString(KEY_BASE_URL, null) ?: BuildConfig.API_BASE_URL
        @Synchronized set(value) {
            prefs.edit().putString(KEY_BASE_URL, normalizeBaseUrl(value)).apply()
        }

    @Synchronized
    fun resetBaseUrl() {
        prefs.edit().remove(KEY_BASE_URL).apply()
    }

    // ===== 历史 / 续播 =====

    @Synchronized
    fun history(): List<WatchRecord> {
        val raw = prefs.getString(KEY_HISTORY, null) ?: return emptyList()
        return try {
            val array = JSONArray(raw)
            (0 until array.length())
                .mapNotNull { watchRecordFromJson(array.optJSONObject(it) ?: return@mapNotNull null) }
                .sortedByDescending { it.updatedAt }
        } catch (_: Exception) {
            emptyList()
        }
    }

    @Synchronized
    fun progressFor(movieId: String): WatchRecord? =
        history().firstOrNull { it.movie.id == movieId }

    @Synchronized
    fun saveProgress(record: WatchRecord) {
        val records = history()
            .filterNot { it.movie.id == record.movie.id }
            .toMutableList()
        records.add(0, record)
        writeHistory(records.take(MAX_HISTORY))
    }

    @Synchronized
    fun removeHistory(movieId: String) {
        writeHistory(history().filterNot { it.movie.id == movieId })
    }

    @Synchronized
    fun clearHistory() {
        prefs.edit().remove(KEY_HISTORY).apply()
    }

    private fun writeHistory(records: List<WatchRecord>) {
        val array = JSONArray()
        records.forEach { array.put(it.toJson()) }
        prefs.edit().putString(KEY_HISTORY, array.toString()).apply()
    }

    // ===== 收藏 =====

    @Synchronized
    fun favorites(): List<MovieStub> {
        val raw = prefs.getString(KEY_FAVORITES, null) ?: return emptyList()
        return try {
            val array = JSONArray(raw)
            (0 until array.length()).mapNotNull { index ->
                array.optJSONObject(index)?.let { movieStubFromJson(it) }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    @Synchronized
    fun isFavorite(movieId: String): Boolean = favorites().any { it.id == movieId }

    /** 返回切换后的状态：true 表示已收藏。 */
    @Synchronized
    fun toggleFavorite(stub: MovieStub): Boolean {
        val current = favorites()
        return if (current.any { it.id == stub.id }) {
            writeFavorites(current.filterNot { it.id == stub.id })
            false
        } else {
            writeFavorites(listOf(stub) + current)
            true
        }
    }

    @Synchronized
    fun removeFavorite(movieId: String) {
        writeFavorites(favorites().filterNot { it.id == movieId })
    }

    @Synchronized
    fun clearFavorites() {
        prefs.edit().remove(KEY_FAVORITES).apply()
    }

    private fun writeFavorites(items: List<MovieStub>) {
        val array = JSONArray()
        items.forEach { array.put(it.toJson()) }
        prefs.edit().putString(KEY_FAVORITES, array.toString()).apply()
    }

    companion object {
        private const val KEY_BASE_URL = "base_url"
        private const val KEY_HISTORY = "history_v1"
        private const val KEY_FAVORITES = "favorites_v1"
        private const val MAX_HISTORY = 80

        fun normalizeBaseUrl(value: String): String {
            var url = value.trim().trimEnd('/')
            if (url.isNotEmpty() && !url.startsWith("http://") && !url.startsWith("https://")) {
                url = "https://$url"
            }
            return url
        }
    }
}

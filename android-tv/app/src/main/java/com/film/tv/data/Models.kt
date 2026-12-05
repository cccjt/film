package com.film.tv.data

import org.json.JSONArray
import org.json.JSONObject

/** 影片（列表与详情共用；详情多 playSources）。 */
data class Movie(
    val id: String,
    val title: String,
    val description: String,
    val coverImage: String,
    val category: String,
    val tags: List<String>,
    val episodes: String,
    val year: String,
    val region: String,
    val language: List<String>,
    val director: String,
    val actors: List<String>,
    val rating: Double,
    val playUrl: String,
    val playSources: List<PlayLine>,
    val createTime: String,
)

data class PlayLine(
    val name: String,
    val episodes: List<Episode>,
)

data class Episode(
    val name: String,
    val url: String,
)

data class Category(
    val typeId: String,
    val typeName: String,
    val parentCategory: String,
    val children: List<Category>,
    val count: Int,
)

data class Stats(
    val total: Int,
    val todayUpdate: Int,
)

data class PageResult(
    val list: List<Movie>,
    val total: Int,
    val page: Int,
)

/** 收藏/历史里保存的影片快照，避免每次都请求详情。 */
data class MovieStub(
    val id: String,
    val title: String,
    val coverImage: String,
    val category: String,
    val year: String,
    val rating: Double,
)

data class WatchRecord(
    val movie: MovieStub,
    val lineIndex: Int,
    val lineName: String,
    val episodeIndex: Int,
    val episodeName: String,
    val positionMs: Long,
    val durationMs: Long,
    val updatedAt: Long,
)

private val DIRECT_MEDIA = Regex("\\.(m3u8|mp4|webm)([?#].*)?$", RegexOption.IGNORE_CASE)

fun Movie.toStub(): MovieStub = MovieStub(
    id = id,
    title = title,
    coverImage = coverImage,
    category = category,
    year = year,
    rating = rating,
)

/** 线路整理：只保留可直连播放的媒体线路（m3u8/mp4/webm），避免分享页地址让播放器报错。 */
fun Movie.buildPlayLines(): List<PlayLine> {
    val parsed = playSources.filter { it.episodes.isNotEmpty() }
    val direct = parsed.filter { line ->
        DIRECT_MEDIA.containsMatchIn(line.episodes.firstOrNull()?.url.orEmpty())
    }
    val fallback = if (playUrl.isNotBlank()) {
        listOf(PlayLine("默认源", listOf(Episode("正片", playUrl))))
    } else {
        emptyList()
    }
    // 优先直链线路；一个直链都没有时才退回原始线路/playUrl（至少给用户一个可尝试的入口）
    val lines = direct.ifEmpty { parsed.ifEmpty { fallback } }
    return lines.sortedBy { line ->
        if (DIRECT_MEDIA.containsMatchIn(line.episodes.firstOrNull()?.url.orEmpty())) 0 else 1
    }
}

fun parseMovie(json: JSONObject): Movie = Movie(
    id = json.optString("id", ""),
    title = json.optString("title", ""),
    description = json.optString("description", ""),
    coverImage = json.optString("coverImage", ""),
    category = json.optString("category", ""),
    tags = json.optJSONArray("tags").toStringList(),
    episodes = json.optString("episodes", ""),
    year = json.optString("year", ""),
    region = json.optString("region", ""),
    language = json.optJSONArray("language").toStringList(),
    director = json.optString("director", ""),
    actors = json.optJSONArray("actors").toStringList(),
    rating = json.optDouble("rating", 0.0),
    playUrl = json.optString("playUrl", ""),
    playSources = parsePlaySources(json.optJSONArray("playSources")),
    createTime = json.optString("createTime", ""),
)

private fun parsePlaySources(array: JSONArray?): List<PlayLine> {
    if (array == null) return emptyList()
    val lines = mutableListOf<PlayLine>()
    for (index in 0 until array.length()) {
        val source = array.optJSONObject(index) ?: continue
        val name = source.optString("vod_play_from", "线路").ifBlank { "线路" }
        val episodesJson = source.optJSONArray("vod_play_url") ?: JSONArray()
        val episodes = mutableListOf<Episode>()
        for (episodeIndex in 0 until episodesJson.length()) {
            val episode = episodesJson.optJSONObject(episodeIndex) ?: continue
            val url = episode.optString("play_url", "").trim()
            if (url.isNotBlank()) {
                val epName = episode.optString("name", "").ifBlank { "第${episodeIndex + 1}集" }
                episodes += Episode(epName, url)
            }
        }
        if (episodes.isNotEmpty()) lines += PlayLine(name, episodes)
    }
    return lines
}

fun parseCategory(json: JSONObject): Category = Category(
    typeId = json.optString("type_id", ""),
    typeName = json.optString("type_name", ""),
    parentCategory = json.optString("parentCategory", ""),
    children = json.optJSONArray("children").toObjectList(::parseCategory),
    count = json.optInt("count", 0),
)

private fun JSONArray?.toStringList(): List<String> {
    if (this == null) return emptyList()
    val out = mutableListOf<String>()
    for (index in 0 until length()) {
        val value = opt(index)
        if (value != null && value != JSONObject.NULL) out += value.toString()
    }
    return out
}

private fun <T> JSONArray?.toObjectList(parser: (JSONObject) -> T): List<T> {
    if (this == null) return emptyList()
    val out = mutableListOf<T>()
    for (index in 0 until length()) {
        optJSONObject(index)?.let { out += parser(it) }
    }
    return out
}

fun MovieStub.toJson(): JSONObject = JSONObject()
    .put("id", id)
    .put("title", title)
    .put("cover", coverImage)
    .put("category", category)
    .put("year", year)
    .put("rating", rating)

fun movieStubFromJson(json: JSONObject): MovieStub = MovieStub(
    id = json.optString("id", ""),
    title = json.optString("title", ""),
    coverImage = json.optString("cover", ""),
    category = json.optString("category", ""),
    year = json.optString("year", ""),
    rating = json.optDouble("rating", 0.0),
)

fun WatchRecord.toJson(): JSONObject = JSONObject()
    .put("movie", movie.toJson())
    .put("lineIndex", lineIndex)
    .put("lineName", lineName)
    .put("episodeIndex", episodeIndex)
    .put("episodeName", episodeName)
    .put("position", positionMs)
    .put("duration", durationMs)
    .put("updatedAt", updatedAt)

fun watchRecordFromJson(json: JSONObject): WatchRecord? {
    val movie = json.optJSONObject("movie") ?: return null
    return WatchRecord(
        movie = movieStubFromJson(movie),
        lineIndex = json.optInt("lineIndex", 0),
        lineName = json.optString("lineName", ""),
        episodeIndex = json.optInt("episodeIndex", 0),
        episodeName = json.optString("episodeName", ""),
        positionMs = json.optLong("position", 0),
        durationMs = json.optLong("duration", 0),
        updatedAt = json.optLong("updatedAt", 0),
    )
}

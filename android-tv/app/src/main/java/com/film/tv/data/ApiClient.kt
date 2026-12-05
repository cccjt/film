package com.film.tv.data

import com.film.tv.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class ApiException(message: String, val code: Int = 0) : Exception(message)

/** 影片接口客户端：所有请求带 X-App-Key，无登录会话。 */
class ApiClient(private val store: Store) {

    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .callTimeout(30, TimeUnit.SECONDS)
        .build()

    private val detailCache = HashMap<String, Movie>()

    suspend fun stats(): Stats? {
        val data = get("video-stats")
        return Stats(
            total = data.optInt("total", 0),
            todayUpdate = data.optInt("todayUpdate", 0),
        )
    }

    suspend fun categories(): List<Category> {
        val data = get("video-categories/front")
        val array = data.optJSONArray("list") ?: return emptyList()
        val list = mutableListOf<Category>()
        for (index in 0 until array.length()) {
            array.optJSONObject(index)?.let { list += parseCategory(it) }
        }
        return list
    }

    suspend fun videos(
        category: String? = null,
        typeName: String? = null,
        keyword: String? = null,
        sort: String? = null,
        page: Int = 1,
        pageSize: Int = 24,
    ): PageResult {
        val data = get(
            "videos",
            mapOf(
                "category" to category,
                "typeName" to typeName,
                "keyword" to keyword,
                "sort" to sort,
                "page" to page.toString(),
                "pageSize" to pageSize.toString(),
            ),
        )
        val array = data.optJSONArray("list") ?: return PageResult(emptyList(), 0, page)
        val list = mutableListOf<Movie>()
        for (index in 0 until array.length()) {
            array.optJSONObject(index)?.let { list += parseMovie(it) }
        }
        return PageResult(list, data.optInt("total", list.size), data.optInt("page", page))
    }

    suspend fun detail(movieId: String): Movie {
        detailCache[movieId]?.let { return it }
        val movie = parseMovie(get("videos/$movieId"))
        detailCache[movieId] = movie
        return movie
    }

    fun cachedDetail(movieId: String): Movie? = detailCache[movieId]

    fun forgetDetail(movieId: String) {
        detailCache.remove(movieId)
    }

    suspend fun ping() {
        get("config")
    }

    /** 封面等资源地址可能是相对路径，按服务器根地址补全。 */
    fun absoluteUrl(raw: String): String {
        val value = raw.trim()
        if (value.isEmpty()) return ""
        if (value.startsWith("//")) return "https:$value"
        if (!value.startsWith("/")) return value
        val origin = store.baseUrl.toHttpUrlOrNull() ?: return value
        return origin.newBuilder().encodedPath(value).build().toString()
    }

    private suspend fun get(path: String, params: Map<String, String?> = emptyMap()): JSONObject =
        withContext(Dispatchers.IO) {
            val base = store.baseUrl.trim().trimEnd('/').toHttpUrlOrNull()
                ?: throw ApiException("服务器地址无效，请在设置中修改")
            val urlBuilder = base.newBuilder()
            path.trim('/').split('/').filter { it.isNotEmpty() }.forEach { urlBuilder.addPathSegment(it) }
            params.forEach { (key, value) ->
                if (!value.isNullOrBlank()) urlBuilder.addQueryParameter(key, value)
            }

            val request = Request.Builder()
                .url(urlBuilder.build())
                .header("X-App-Key", BuildConfig.APP_ACCESS_KEY)
                .header("Accept", "application/json")
                .get()
                .build()

            val response = try {
                client.newCall(request).execute()
            } catch (e: Exception) {
                throw ApiException("无法连接服务器，请检查网络或服务器地址")
            }

            response.use { resp ->
                val body = try {
                    resp.body?.string().orEmpty()
                } catch (e: Exception) {
                    throw ApiException("读取服务器响应失败")
                }
                if (body.isBlank()) {
                    throw ApiException("服务器无响应（HTTP ${resp.code}）", resp.code)
                }
                val json = try {
                    JSONObject(body)
                } catch (e: Exception) {
                    throw ApiException("服务器返回格式异常（HTTP ${resp.code}）", resp.code)
                }
                val code = json.optInt("code", resp.code)
                if (code != 200) {
                    val message = json.optString("message").ifBlank { defaultMessage(code) }
                    throw ApiException(message, code)
                }
                json.optJSONObject("data") ?: JSONObject()
            }
        }

    private fun defaultMessage(code: Int): String = when {
        code == 401 -> "访问密钥无效，请在设置中检查服务器"
        code == 403 -> "没有访问权限"
        code == 404 -> "内容不存在"
        code >= 500 -> "服务器内部错误"
        else -> "请求失败（$code）"
    }
}

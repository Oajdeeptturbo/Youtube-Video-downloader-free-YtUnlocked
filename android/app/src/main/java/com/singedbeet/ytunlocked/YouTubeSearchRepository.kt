package com.singedbeet.ytunlocked

import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import okhttp3.Dns
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.net.Inet4Address
import java.net.InetAddress
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

object YouTubeSearchRepository {

    private val ipv4Dns = object : Dns {
        override fun lookup(hostname: String): List<InetAddress> {
            val all = Dns.SYSTEM.lookup(hostname)
            val v4 = all.filterIsInstance<Inet4Address>()
            return v4.ifEmpty { all }
        }
    }

    private val client: OkHttpClient = OkHttpClient.Builder()
        .dns(ipv4Dns)
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val initialDataRegex = Regex("""var ytInitialData\s*=\s*(\{.*?\});</script>""")

    private const val USER_AGENT =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

    private data class CacheEntry(val timestampMs: Long, val items: List<VideoItem>)

    private val cache = ConcurrentHashMap<String, CacheEntry>()
    private const val CACHE_TTL_MS = 300_000L

    fun clearCache() {
        cache.clear()
    }

    fun warmup() {
        runCatching {
            val req = Request.Builder()
                .url("https://www.youtube.com/generate_204")
                .header("User-Agent", USER_AGENT)
                .build()
            client.newCall(req).execute().close()
        }
    }

    fun searchOrResolve(query: String, maxResults: Int = 15): List<VideoItem> {
        val cleaned = query.trim()
        if (cleaned.isEmpty()) return emptyList()

        val key = "$maxResults:${cleaned.lowercase()}"
        val now = System.currentTimeMillis()
        cache[key]?.let { cached ->
            if (now - cached.timestampMs < CACHE_TTL_MS) return cached.items
        }

        val isUrl = cleaned.startsWith("http://") || cleaned.startsWith("https://")
        TerminalLogger.log("search", if (isUrl) "Resolving URL: $cleaned" else "Searching YouTube: $cleaned")
        val results = if (isUrl) {
            resolveUrlViaYtDlp(cleaned)
        } else {
            val fast = searchFast(cleaned, maxResults)
            if (fast.isNotEmpty()) {
                fast
            } else {
                TerminalLogger.log("search", "Fast search returned 0 results, falling back to native yt-dlp...")
                searchViaYtDlp(cleaned, maxResults)
            }
        }

        if (results.isNotEmpty()) {
            cache[key] = CacheEntry(now, results)
        }
        return results
    }

    fun resolveQuickSingle(url: String): VideoItem {
        val id = extractYoutubeId(url)
        // Fast metadata lookup via YouTube oEmbed (<300ms) so share sheet updates immediately.
        runCatching {
            val encoded = java.net.URLEncoder.encode(url, "UTF-8")
            val req = Request.Builder()
                .url("https://www.youtube.com/oembed?url=$encoded&format=json")
                .header("User-Agent", USER_AGENT)
                .build()
            client.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    val obj = JSONObject(resp.body?.string().orEmpty())
                    val title = obj.optString("title", "").trim()
                    val author = obj.optString("author_name", "").trim()
                    val thumb = obj.optString("thumbnail_url", "").trim()
                    if (title.isNotEmpty()) {
                        return VideoItem(
                            videoId = id,
                            title = title,
                            url = url,
                            channel = author.ifBlank { "YouTube" },
                            durationSeconds = null,
                            durationText = "Ready",
                            viewsText = "",
                            thumbnailUrl = thumb.ifBlank { "https://i.ytimg.com/vi/$id/hqdefault.jpg" },
                        )
                    }
                }
            }
        }
        val resolved = runCatching { resolveUrlViaYtDlp(url) }.getOrDefault(emptyList())
        if (resolved.isNotEmpty()) return resolved.first()
        return VideoItem(
            videoId = id,
            title = "Shared YouTube Video ($id)",
            url = url,
            channel = "YouTube",
            durationSeconds = null,
            durationText = "Unknown",
            viewsText = "",
            thumbnailUrl = "https://i.ytimg.com/vi/$id/hqdefault.jpg",
        )
    }

    private fun searchFast(query: String, maxResults: Int): List<VideoItem> {
        // Primary: Innertube JSON API (videos filter sp=EgIQAQ==)
        runCatching {
            val bodyJson = JSONObject().apply {
                put("context", JSONObject().apply {
                    put("client", JSONObject().apply {
                        put("clientName", "WEB")
                        put("clientVersion", "2.20241201.00.00")
                        put("hl", "en")
                        put("gl", "US")
                    })
                })
                put("query", query)
                put("params", "EgIQAQ==")
            }.toString()

            val req = Request.Builder()
                .url("https://www.youtube.com/youtubei/v1/search")
                .header("User-Agent", USER_AGENT)
                .post(bodyJson.toRequestBody(jsonMedia))
                .build()

            client.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    val raw = resp.body?.string().orEmpty()
                    if (raw.isNotEmpty()) {
                        val parsed = parseSearchJson(JSONObject(raw), maxResults)
                        if (parsed.isNotEmpty()) return parsed
                    }
                }
            }
        }

        // Fallback: YouTube HTML ytInitialData
        runCatching {
            val encoded = java.net.URLEncoder.encode(query, "UTF-8")
            val req = Request.Builder()
                .url("https://www.youtube.com/results?search_query=$encoded&sp=EgIQAQ%3D%3D")
                .header("User-Agent", USER_AGENT)
                .header("Accept-Language", "en-US,en;q=0.9")
                .build()
            client.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    val html = resp.body?.string().orEmpty()
                    val match = initialDataRegex.find(html)
                    if (match != null) {
                        val parsed = parseSearchJson(JSONObject(match.groupValues[1]), maxResults)
                        if (parsed.isNotEmpty()) return parsed
                    }
                }
            }
        }

        return emptyList()
    }

    private fun resolveUrlViaYtDlp(url: String): List<VideoItem> {
        TerminalLogger.log("yt-dlp", "Metadata inspect (--flat-playlist --dump-single-json): $url")
        val req = YoutubeDLRequest(url).apply {
            addOption("--flat-playlist")
            addOption("--dump-single-json")
            addOption("--no-warnings")
            addOption("--skip-download")
        }
        val res = YoutubeDL.getInstance().execute(req, null, null)
        if (!res.err.isNullOrBlank()) {
            TerminalLogger.log("yt-dlp", res.err)
        }
        val raw = res.out?.trim().orEmpty()
        if (raw.isEmpty()) return emptyList()

        val root = JSONObject(raw)
        val entries = root.optJSONArray("entries")
        return if (entries != null) {
            val out = mutableListOf<VideoItem>()
            val seen = HashSet<String>()
            for (i in 0 until entries.length()) {
                entries.optJSONObject(i)?.let { obj ->
                    parseYtDlpEntry(obj)?.let { item ->
                        if (seen.add(item.videoId)) out.add(item)
                    }
                }
            }
            out
        } else {
            listOfNotNull(parseYtDlpEntry(root))
        }
    }

    private fun searchViaYtDlp(query: String, maxResults: Int): List<VideoItem> {
        return resolveUrlViaYtDlp("ytsearch$maxResults:$query")
    }

    private fun parseYtDlpEntry(obj: JSONObject): VideoItem? {
        val vid = obj.optString("id", "").ifBlank { return null }
        val url = obj.optString("webpage_url", "").ifBlank {
            val rawUrl = obj.optString("url", "")
            if (rawUrl.startsWith("http")) rawUrl else "https://www.youtube.com/watch?v=$vid"
        }
        val dur = if (obj.has("duration") && !obj.isNull("duration")) obj.optLong("duration") else null
        val channel = obj.optString("channel")
            .ifBlank { obj.optString("uploader") }
            .ifBlank { "YouTube" }
        val thumb = obj.optString("thumbnail").ifBlank { "https://i.ytimg.com/vi/$vid/hqdefault.jpg" }
        return VideoItem(
            videoId = vid,
            title = obj.optString("title", "Untitled video"),
            url = url,
            channel = channel,
            durationSeconds = dur,
            durationText = formatDuration(dur),
            viewsText = "",
            thumbnailUrl = thumb,
        )
    }

    private fun parseSearchJson(root: JSONObject, maxResults: Int): List<VideoItem> {
        val results = mutableListOf<VideoItem>()
        val seen = HashSet<String>()

        fun visit(node: Any?) {
            if (results.size >= maxResults || node == null) return
            when (node) {
                is JSONObject -> {
                    val vr = node.optJSONObject("videoRenderer")
                        ?: node.optJSONObject("compactVideoRenderer")
                    if (vr != null) {
                        val vid = vr.optString("videoId", "")
                        if (vid.isNotEmpty() && seen.add(vid)) {
                            val title = runsText(vr.optJSONObject("title")).ifBlank { "Untitled video" }
                            val channel = runsText(vr.optJSONObject("ownerText"))
                                .ifBlank { runsText(vr.optJSONObject("longBylineText")) }
                                .ifBlank { runsText(vr.optJSONObject("shortBylineText")) }
                                .ifBlank { "YouTube" }
                            val durText = runsText(vr.optJSONObject("lengthText")).trim()
                            val durSec = parseTimestamp(durText)
                            val viewsRaw = runsText(vr.optJSONObject("shortViewCountText"))
                                .ifBlank { runsText(vr.optJSONObject("viewCountText")) }
                                .trim()
                            val views = if (viewsRaw.isNotEmpty() &&
                                !viewsRaw.contains("view", ignoreCase = true) &&
                                !viewsRaw.contains("watching", ignoreCase = true)
                            ) {
                                "$viewsRaw views"
                            } else {
                                viewsRaw
                            }
                            val thumbs = vr.optJSONObject("thumbnail")?.optJSONArray("thumbnails")
                            val thumbUrl = if (thumbs != null && thumbs.length() > 0) {
                                thumbs.optJSONObject(thumbs.length() - 1)?.optString("url")
                                    ?.ifBlank { "https://i.ytimg.com/vi/$vid/hqdefault.jpg" }
                                    ?: "https://i.ytimg.com/vi/$vid/hqdefault.jpg"
                            } else {
                                "https://i.ytimg.com/vi/$vid/hqdefault.jpg"
                            }

                            results.add(
                                VideoItem(
                                    videoId = vid,
                                    title = title,
                                    url = "https://www.youtube.com/watch?v=$vid",
                                    channel = channel,
                                    durationSeconds = durSec,
                                    durationText = durText.ifBlank { "Live / Unknown" },
                                    viewsText = views,
                                    thumbnailUrl = thumbUrl,
                                )
                            )
                        }
                        return
                    }
                    val keys = node.keys()
                    while (keys.hasNext() && results.size < maxResults) {
                        visit(node.opt(keys.next()))
                    }
                }
                is JSONArray -> {
                    for (i in 0 until node.length()) {
                        if (results.size >= maxResults) break
                        visit(node.opt(i))
                    }
                }
            }
        }

        visit(root)
        return results
    }

    private fun runsText(obj: JSONObject?): String {
        if (obj == null) return ""
        val simple = obj.optString("simpleText", "")
        if (simple.isNotEmpty()) return simple
        val runs = obj.optJSONArray("runs") ?: return ""
        val sb = StringBuilder()
        for (i in 0 until runs.length()) {
            val text = runs.optJSONObject(i)?.optString("text", "").orEmpty()
            sb.append(text)
        }
        return sb.toString()
    }
}

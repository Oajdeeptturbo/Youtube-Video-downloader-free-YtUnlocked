package com.singedbeet.ytunlocked

import android.content.Context
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.net.Inet4Address
import java.net.InetAddress
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit

enum class UpdateChannelOption(val label: String, val releaseApiUrl: String) {
    STABLE("Stable", "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"),
    NIGHTLY("Nightly", "https://api.github.com/repos/yt-dlp/yt-dlp-nightly-builds/releases/latest");

    fun toYoutubeDLChannel(): YoutubeDL.UpdateChannel {
        return when (this) {
            STABLE -> YoutubeDL.UpdateChannel.STABLE
            NIGHTLY -> YoutubeDL.UpdateChannel.NIGHTLY
        }
    }
}

data class EngineVersions(
    val ytDlpVersion: String = "Checking...",
    val ffmpegVersion: String = "Checking...",
    val latestYtDlpTag: String? = null,
    val latestFfmpegBundleTag: String? = null,
    val ytDlpUpdateAvailable: Boolean = false,
    val ffmpegBundleUpdateAvailable: Boolean = false,
    val lastCheckedAt: String? = null,
    val statusNote: String = "Engine check pending...",
)

data class PendingUpdatePrompt(
    val currentYtDlp: String,
    val latestYtDlp: String,
    val channel: UpdateChannelOption,
    val ffmpegInstalled: String,
    val latestFfmpegBundleTag: String?,
    val ffmpegBundleUpdateAvailable: Boolean,
)

object EngineUpdater {

    private const val BUNDLED_YOUTUBEDL_ANDROID_VERSION = "0.18.1"
    private const val FFMPEG_BUNDLE_API_URL =
        "https://api.github.com/repos/junkfood02/youtubedl-android/releases/latest"

    private val ipv4Dns = object : Dns {
        override fun lookup(hostname: String): List<InetAddress> {
            val all = Dns.SYSTEM.lookup(hostname)
            val v4 = all.filterIsInstance<Inet4Address>()
            return v4.ifEmpty { all }
        }
    }

    private val client: OkHttpClient = OkHttpClient.Builder()
        .dns(ipv4Dns)
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .build()

    fun readInstalledVersions(context: Context): Pair<String, String> {
        val ytdlp = readYtDlpVersion(context)
        val ffmpeg = readFfmpegVersion(context)
        return ytdlp to ffmpeg
    }

    private fun readYtDlpVersion(context: Context): String {
        val cached = YoutubeDL.getInstance().version(context)?.trim().orEmpty()
        if (cached.isNotEmpty()) return cached

        return runCatching {
            val req = YoutubeDLRequest("--version")
            val res = YoutubeDL.getInstance().execute(req, null, null)
            res.out?.lineSequence()?.firstOrNull()?.trim().orEmpty()
        }.getOrNull().orEmpty().ifBlank { "Bundled ($BUNDLED_YOUTUBEDL_ANDROID_VERSION)" }
    }

    private fun readFfmpegVersion(context: Context): String {
        return runCatching {
            val nativeDir = context.applicationInfo.nativeLibraryDir
            val ffmpegBin = File(nativeDir, "libffmpeg.so")
            if (!ffmpegBin.exists()) return@runCatching "Bundled ($BUNDLED_YOUTUBEDL_ANDROID_VERSION)"

            val usrLib = File(
                context.noBackupFilesDir,
                "youtubedl-android/packages/ffmpeg/usr/lib"
            )
            val pb = ProcessBuilder(ffmpegBin.absolutePath, "-version")
            val env = pb.environment()
            val prevLd = env["LD_LIBRARY_PATH"].orEmpty()
            val ldParts = listOf(usrLib.absolutePath, nativeDir, prevLd).filter { it.isNotBlank() }
            env["LD_LIBRARY_PATH"] = ldParts.joinToString(":")
            pb.redirectErrorStream(true)

            val proc = pb.start()
            val firstLine = proc.inputStream.bufferedReader().use { it.readLine()?.trim().orEmpty() }
            proc.waitFor()

            if (firstLine.startsWith("ffmpeg version ", ignoreCase = true)) {
                firstLine.removePrefix("ffmpeg version ").substringBefore(" Copyright").trim()
            } else {
                firstLine.ifBlank { "Bundled ($BUNDLED_YOUTUBEDL_ANDROID_VERSION)" }
            }
        }.getOrDefault("Bundled ($BUNDLED_YOUTUBEDL_ANDROID_VERSION)")
    }

    fun checkForUpdates(
        context: Context,
        channel: UpdateChannelOption,
    ): Pair<EngineVersions, PendingUpdatePrompt?> {
        val (installedYtDlp, installedFfmpeg) = readInstalledVersions(context)
        TerminalLogger.log("update", "Installed yt-dlp: $installedYtDlp | FFmpeg: $installedFfmpeg")
        TerminalLogger.log("update", "Checking latest ${channel.label} yt-dlp & FFmpeg bundle...")

        val latestYtDlp = fetchLatestReleaseTag(channel.releaseApiUrl)
        val latestFfmpegBundle = fetchLatestReleaseTag(FFMPEG_BUNDLE_API_URL)
        val nowStamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())

        val ytDlpNewer = latestYtDlp != null && isVersionNewer(installedYtDlp, latestYtDlp)
        val ffmpegNewer = latestFfmpegBundle != null &&
            isVersionNewer(BUNDLED_YOUTUBEDL_ANDROID_VERSION, latestFfmpegBundle)

        val note = when {
            latestYtDlp == null -> "Could not reach GitHub releases (offline or rate-limited)."
            ytDlpNewer -> "yt-dlp update available: $latestYtDlp (current: $installedYtDlp)"
            else -> "yt-dlp is up to date ($installedYtDlp)."
        }
        TerminalLogger.log("update", note)
        if (latestFfmpegBundle != null) {
            TerminalLogger.log(
                "update",
                "FFmpeg native runtime: $installedFfmpeg (engine module $BUNDLED_YOUTUBEDL_ANDROID_VERSION, latest upstream $latestFfmpegBundle)"
            )
        }

        val versions = EngineVersions(
            ytDlpVersion = installedYtDlp,
            ffmpegVersion = installedFfmpeg,
            latestYtDlpTag = latestYtDlp,
            latestFfmpegBundleTag = latestFfmpegBundle,
            ytDlpUpdateAvailable = ytDlpNewer,
            ffmpegBundleUpdateAvailable = ffmpegNewer,
            lastCheckedAt = nowStamp,
            statusNote = note,
        )

        val prompt = if (ytDlpNewer && latestYtDlp != null) {
            PendingUpdatePrompt(
                currentYtDlp = installedYtDlp,
                latestYtDlp = latestYtDlp,
                channel = channel,
                ffmpegInstalled = installedFfmpeg,
                latestFfmpegBundleTag = latestFfmpegBundle,
                ffmpegBundleUpdateAvailable = ffmpegNewer,
            )
        } else {
            null
        }

        return versions to prompt
    }

    fun installYtDlpUpdate(context: Context, channel: UpdateChannelOption): Pair<Boolean, String> {
        TerminalLogger.log("update", "User approved update. Downloading yt-dlp (${channel.label})...")
        return try {
            val status = YoutubeDL.getInstance().updateYoutubeDL(context, channel.toYoutubeDLChannel())
            val newVersion = readYtDlpVersion(context)
            when (status) {
                YoutubeDL.UpdateStatus.DONE -> {
                    val msg = "Updated yt-dlp to $newVersion"
                    TerminalLogger.log("update", msg)
                    true to msg
                }
                YoutubeDL.UpdateStatus.ALREADY_UP_TO_DATE -> {
                    val msg = "yt-dlp is already up to date ($newVersion)"
                    TerminalLogger.log("update", msg)
                    true to msg
                }
                else -> {
                    val msg = "yt-dlp update finished ($newVersion)"
                    TerminalLogger.log("update", msg)
                    true to msg
                }
            }
        } catch (t: Throwable) {
            val msg = "yt-dlp update failed: ${t.message ?: "Unknown error"}"
            TerminalLogger.log("ERROR", msg)
            false to msg
        }
    }

    private fun fetchLatestReleaseTag(apiUrl: String): String? {
        return runCatching {
            val req = Request.Builder()
                .url(apiUrl)
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", "YT-Unlocked-Android")
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@runCatching null
                val body = resp.body?.string().orEmpty()
                if (body.isEmpty()) return@runCatching null
                JSONObject(body).optString("tag_name", "").trim().ifBlank { null }
            }
        }.getOrNull()
    }

    internal fun isVersionNewer(currentRaw: String, remoteRaw: String): Boolean {
        val currentClean = currentRaw.trim().removePrefix("v").removePrefix("V")
        val remoteClean = remoteRaw.trim().removePrefix("v").removePrefix("V")
        if (remoteClean.isBlank()) return false
        if (currentClean.startsWith("Bundled", ignoreCase = true)) {
            return !remoteClean.equals(BUNDLED_YOUTUBEDL_ANDROID_VERSION, ignoreCase = true)
        }

        val currentNums = Regex("""\d+""").findAll(currentClean).map { it.value.toLongOrNull() ?: 0L }.toList()
        val remoteNums = Regex("""\d+""").findAll(remoteClean).map { it.value.toLongOrNull() ?: 0L }.toList()
        if (currentNums.isNotEmpty() && remoteNums.isNotEmpty()) {
            val maxLen = maxOf(currentNums.size, remoteNums.size)
            for (i in 0 until maxLen) {
                val c = currentNums.getOrElse(i) { 0L }
                val r = remoteNums.getOrElse(i) { 0L }
                if (r != c) return r > c
            }
            return false
        }
        return !currentClean.equals(remoteClean, ignoreCase = true)
    }
}

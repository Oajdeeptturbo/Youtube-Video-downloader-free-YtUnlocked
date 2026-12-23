package com.singedbeet.ytunlocked

import java.util.Locale

enum class StreamMode(
    val label: String,
    val subtitle: String,
) {
    VIDEO_AUDIO("Video + Audio", "MP4 • Movies"),
    VIDEO_ONLY("Video Only", "Silent • Movies"),
    AUDIO_ONLY("Audio Only", "MP3 • Music"),
}

enum class VideoQuality(
    val label: String,
    val subtitle: String,
    val maxHeight: Int,
) {
    HD_720("720p", "HD", 720),
    FHD_1080("1080p", "Full HD", 1080),
    QHD_1440("2K", "1440p", 1440),
    UHD_2160("4K", "2160p", 2160),
}

enum class SavedStatus {
    SAVED,
    QUEUED,
    DOWNLOADING,
    DOWNLOADED,
    FAILED,
}

data class VideoItem(
    val videoId: String,
    val title: String,
    val url: String,
    val channel: String,
    val durationSeconds: Long?,
    val durationText: String,
    val viewsText: String,
    val thumbnailUrl: String,
)

data class CollectionEntry(
    val id: Long,
    val videoId: String,
    val title: String,
    val url: String,
    val channel: String,
    val durationSeconds: Long?,
    val durationText: String,
    val thumbnailUrl: String,
    val status: SavedStatus,
    val addedAtMs: Long,
)

data class DownloadedEntry(
    val id: Long,
    val videoId: String,
    val title: String,
    val channel: String,
    val durationText: String,
    val thumbnailUrl: String,
    val contentUri: String,
    val displayPath: String,
    val mimeType: String,
    val isAudioOnly: Boolean,
    val sizeBytes: Long,
    val downloadedAtMs: Long,
)

fun formatFileSize(bytes: Long): String {
    if (bytes <= 0L) return ""
    val mb = bytes / (1024.0 * 1024.0)
    return if (mb >= 1024.0) {
        String.format(Locale.US, "%.2f GB", mb / 1024.0)
    } else if (mb >= 1.0) {
        String.format(Locale.US, "%.1f MB", mb)
    } else {
        String.format(Locale.US, "%.0f KB", bytes / 1024.0)
    }
}

data class DownloadUiState(
    val isDownloading: Boolean = false,
    val currentTitle: String = "",
    val statusText: String = "Ready.",
    val detailText: String = "Idle — ready to search or share a YouTube link.",
    val progressFraction: Float = 0f,
    val metricsText: String = "",
    val queueRemaining: Int = 0,
)

data class CompletedMediaPrompt(
    val title: String,
    val displayPath: String,
    val contentUri: String,
    val mimeType: String,
    val isAudioOnly: Boolean,
    val sizeBytes: Long,
    val thumbnailUrl: String = "",
)

fun formatDuration(seconds: Long?): String {
    if (seconds == null || seconds < 0) return "Live / Unknown"
    val hrs = seconds / 3600
    val mins = (seconds % 3600) / 60
    val secs = seconds % 60
    return if (hrs > 0) {
        String.format(Locale.US, "%d:%02d:%02d", hrs, mins, secs)
    } else {
        String.format(Locale.US, "%02d:%02d", mins, secs)
    }
}

fun parseTimestamp(raw: String): Long? {
    val clean = raw.trim()
    if (clean.isEmpty()) return null
    clean.toLongOrNull()?.let { return it.coerceAtLeast(0L) }
    val parts = clean.split(":")
    return when (parts.size) {
        2 -> {
            val m = parts[0].toLongOrNull() ?: return null
            val s = parts[1].toLongOrNull() ?: return null
            (m * 60 + s).coerceAtLeast(0L)
        }
        3 -> {
            val h = parts[0].toLongOrNull() ?: return null
            val m = parts[1].toLongOrNull() ?: return null
            val s = parts[2].toLongOrNull() ?: return null
            (h * 3600 + m * 60 + s).coerceAtLeast(0L)
        }
        else -> null
    }
}

private val URL_REGEX = Regex("""https?://[^\s<>"']+""")

fun extractSharedUrl(sharedText: String?): String? {
    if (sharedText.isNullOrBlank()) return null
    return URL_REGEX.find(sharedText)?.value?.trimEnd('.', ',', ';', ')')
}

fun extractYoutubeId(url: String): String {
    val shortMatch = Regex("""youtu\.be/([A-Za-z0-9_-]{6,})""").find(url)
    if (shortMatch != null) return shortMatch.groupValues[1]
    val vMatch = Regex("""[?&]v=([A-Za-z0-9_-]{6,})""").find(url)
    if (vMatch != null) return vMatch.groupValues[1]
    val shortsMatch = Regex("""youtube\.com/shorts/([A-Za-z0-9_-]{6,})""").find(url)
    if (shortsMatch != null) return shortsMatch.groupValues[1]
    return url.hashCode().toString()
}

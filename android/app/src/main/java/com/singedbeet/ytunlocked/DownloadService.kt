package com.singedbeet.ytunlocked

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.atomic.AtomicInteger

data class DownloadTask(
    val videoId: String,
    val title: String,
    val url: String,
    val channel: String,
    val durationText: String,
    val thumbnailUrl: String,
    val streamMode: StreamMode,
    val quality: VideoQuality,
    val trimStartSec: Long?,
    val trimEndSec: Long?,
    val fromCollection: Boolean,
)

class DownloadService : Service() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val queue = ConcurrentLinkedQueue<DownloadTask>()
    private var workerJob: Job? = null
    @Volatile
    private var activeProcessId: String? = null
    @Volatile
    private var cancelCurrentFlag = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_CANCEL_ALL -> {
                cancelCurrentFlag = true
                queue.clear()
                activeProcessId?.let { pid ->
                    runCatching { YoutubeDL.getInstance().destroyProcessById(pid) }
                }
                _uiState.value = DownloadUiState(
                    isDownloading = false,
                    statusText = "Cancelled.",
                    detailText = "Cancelled by user.",
                )
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_ENQUEUE -> {
                val videoId = intent.getStringExtra(EXTRA_VIDEO_ID).orEmpty()
                val title = intent.getStringExtra(EXTRA_TITLE).orEmpty()
                val url = intent.getStringExtra(EXTRA_URL).orEmpty()
                val channel = intent.getStringExtra(EXTRA_CHANNEL).orEmpty()
                val durationText = intent.getStringExtra(EXTRA_DURATION_TEXT).orEmpty()
                val thumbnailUrl = intent.getStringExtra(EXTRA_THUMB_URL).orEmpty()
                val modeName = intent.getStringExtra(EXTRA_MODE) ?: StreamMode.VIDEO_AUDIO.name
                val qualityName = intent.getStringExtra(EXTRA_QUALITY) ?: VideoQuality.FHD_1080.name
                val trimStart = if (intent.hasExtra(EXTRA_TRIM_START)) intent.getLongExtra(EXTRA_TRIM_START, 0L) else null
                val trimEnd = if (intent.hasExtra(EXTRA_TRIM_END)) intent.getLongExtra(EXTRA_TRIM_END, 0L) else null
                val fromCollection = intent.getBooleanExtra(EXTRA_FROM_COLLECTION, false)

                if (url.isNotBlank()) {
                    val vid = videoId.ifBlank { extractYoutubeId(url) }
                    val task = DownloadTask(
                        videoId = vid,
                        title = title.ifBlank { "YouTube Video" },
                        url = url,
                        channel = channel.ifBlank { "YouTube" },
                        durationText = durationText.ifBlank { "Unknown" },
                        thumbnailUrl = thumbnailUrl.ifBlank { "https://i.ytimg.com/vi/$vid/hqdefault.jpg" },
                        streamMode = runCatching { StreamMode.valueOf(modeName) }.getOrDefault(StreamMode.VIDEO_AUDIO),
                        quality = runCatching { VideoQuality.valueOf(qualityName) }.getOrDefault(VideoQuality.FHD_1080),
                        trimStartSec = trimStart,
                        trimEndSec = trimEnd,
                        fromCollection = fromCollection,
                    )
                    queue.add(task)
                    runCatching {
                        startForeground(NOTIF_ID, buildProgressNotification("Preparing download...", 0, true))
                    }
                    ensureWorkerRunning()
                }
            }
        }
        return START_NOT_STICKY
    }

    private fun ensureWorkerRunning() {
        if (workerJob?.isActive == true) return
        cancelCurrentFlag = false
        workerJob = serviceScope.launch {
            val pm = getSystemService(PowerManager::class.java)
            val wakeLock = runCatching {
                pm?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "YTUnlocked::DownloadWakeLock")?.apply {
                    setReferenceCounted(false)
                    acquire(4 * 60 * 60 * 1000L)
                }
            }.getOrNull()
            try {
            val app = application as YTUnlockedApp
            val store = app.collectionStore
            val stagingRoot = File(cacheDir, "dl_stage")
            runCatching { stagingRoot.deleteRecursively() }
            stagingRoot.mkdirs()

            while (true) {
                val task = queue.poll() ?: break
                if (cancelCurrentFlag) break

                val remaining = queue.size
                if (task.fromCollection) {
                    store.updateStatus(task.videoId, SavedStatus.DOWNLOADING)
                    _collectionUpdated.tryEmit(Unit)
                }

                _uiState.value = DownloadUiState(
                    isDownloading = true,
                    currentTitle = task.title,
                    statusText = "Downloading: ${task.title}",
                    detailText = "Connecting to YouTube & fetching ${task.quality.label} stream metadata...",
                    progressFraction = 0f,
                    metricsText = "Starting...",
                    queueRemaining = remaining,
                )
                updateProgressNotification("Downloading: ${task.title}", 0, true)

                val taskDir = File(stagingRoot, UUID.randomUUID().toString()).apply { mkdirs() }
                val pid = UUID.randomUUID().toString()
                activeProcessId = pid
                var currentDetail = "Extracting video formats & stream URLs..."

                try {
                    val clientStrategies: List<String?> = listOf(
                        null,
                        "youtube:player_client=tv,web_safari,web",
                        "youtube:player_client=android_vr,ios,mweb",
                    )
                    TerminalLogger.log(
                        "yt-dlp",
                        "Starting download [${task.streamMode.name} / ${task.quality.label}]: ${task.url}"
                    )
                    var lastErr: Throwable? = null
                    for ((idx, clientArgs) in clientStrategies.withIndex()) {
                        if (cancelCurrentFlag) break
                        if (idx > 0) {
                            taskDir.listFiles()?.forEach { it.deleteRecursively() }
                            currentDetail = "Retrying with alternate YouTube player client..."
                            _uiState.value = _uiState.value.copy(detailText = currentDetail)
                            TerminalLogger.log("WARN", "Retrying download with alternate YouTube client ($clientArgs)...")
                        }
                        val req = buildRequest(task, taskDir, clientArgs)
                        try {
                            val dlResponse = YoutubeDL.getInstance().execute(req, pid) { progress, etaInSeconds, line ->
                                if (!line.isNullOrBlank()) {
                                    TerminalLogger.log("yt-dlp", line)
                                    currentDetail = describeEngineActivity(line, currentDetail)
                                }
                                val pct = progress.coerceIn(0f, 100f)
                                val etaTxt = if (etaInSeconds >= 0) formatDuration(etaInSeconds) else "--"
                                val activeDetail = if (pct > 0f && currentDetail.startsWith("Extracting")) {
                                    "Downloading media stream (${pct.toInt()}% • ETA $etaTxt)..."
                                } else {
                                    currentDetail
                                }
                                _uiState.value = DownloadUiState(
                                    isDownloading = true,
                                    currentTitle = task.title,
                                    statusText = "Downloading: ${task.title}",
                                    detailText = activeDetail,
                                    progressFraction = pct / 100f,
                                    metricsText = "${pct.toInt()}% • ETA $etaTxt",
                                    queueRemaining = queue.size,
                                )
                                updateProgressNotification(task.title, pct.toInt(), false)
                            }
                            TerminalLogger.log("yt-dlp", dlResponse.out)
                            TerminalLogger.log("yt-dlp", dlResponse.err)
                            lastErr = null
                            break
                        } catch (attemptErr: Throwable) {
                            lastErr = attemptErr
                            val msg = attemptErr.message.orEmpty()
                            val isRetryable = msg.contains("403") || msg.contains("Forbidden", ignoreCase = true)
                            if (cancelCurrentFlag || !isRetryable || idx == clientStrategies.lastIndex) {
                                throw attemptErr
                            }
                        }
                    }
                    if (lastErr != null) throw lastErr

                    val outputFile = taskDir.listFiles()
                        ?.filter { it.isFile && !it.name.endsWith(".part") && !it.name.endsWith(".ytdl") }
                        ?.maxByOrNull { it.lastModified() }
                        ?: throw IllegalStateException("No output file produced by yt-dlp.")

                    val isAudio = task.streamMode == StreamMode.AUDIO_ONLY
                    _uiState.value = _uiState.value.copy(
                        statusText = "Saving to ${if (isAudio) "Music" else "Movies"}...",
                        detailText = "Exporting final file to ${if (isAudio) "Music/YT Unlocked" else "Movies/YT Unlocked"}...",
                        progressFraction = 1f,
                        metricsText = "Finalizing...",
                    )

                    val exported = MediaExporter.exportToPublicLibrary(
                        context = applicationContext,
                        sourceFile = outputFile,
                        isAudioOnly = isAudio,
                    )

                    store.addDownloaded(
                        videoId = task.videoId,
                        title = task.title,
                        channel = task.channel,
                        durationText = task.durationText,
                        thumbnailUrl = task.thumbnailUrl,
                        contentUri = exported.uri.toString(),
                        displayPath = exported.displayPath,
                        mimeType = exported.mimeType,
                        isAudioOnly = isAudio,
                        sizeBytes = exported.sizeBytes,
                    )

                    if (task.fromCollection) {
                        store.updateStatus(task.videoId, SavedStatus.DOWNLOADED)
                    }
                    _collectionUpdated.tryEmit(Unit)

                    notifyDownloadComplete(task, exported)

                    val completed = CompletedMediaPrompt(
                        title = task.title,
                        displayPath = exported.displayPath,
                        contentUri = exported.uri.toString(),
                        mimeType = exported.mimeType,
                        isAudioOnly = isAudio,
                        sizeBytes = exported.sizeBytes,
                        thumbnailUrl = task.thumbnailUrl,
                    )
                    _lastCompletedMedia.value = completed
                    _completedPrompt.value = completed

                    _uiState.value = DownloadUiState(
                        isDownloading = queue.isNotEmpty(),
                        currentTitle = task.title,
                        statusText = "Saved to ${exported.displayPath}",
                        detailText = "Completed — saved to ${exported.displayPath}",
                        progressFraction = 1f,
                        metricsText = "Complete",
                        queueRemaining = queue.size,
                    )
                } catch (t: Throwable) {
                    if (task.fromCollection) {
                        store.updateStatus(
                            task.videoId,
                            if (cancelCurrentFlag) SavedStatus.SAVED else SavedStatus.FAILED
                        )
                        _collectionUpdated.tryEmit(Unit)
                    }
                    if (!cancelCurrentFlag) {
                        val errReason = t.message ?: t.javaClass.simpleName
                        TerminalLogger.log("ERROR", "Download failed (${task.title}): $errReason")
                        _uiState.value = DownloadUiState(
                            isDownloading = queue.isNotEmpty(),
                            currentTitle = task.title,
                            statusText = "Error: $errReason",
                            detailText = "Failed: $errReason",
                            progressFraction = 0f,
                            metricsText = "Failed",
                            queueRemaining = queue.size,
                        )
                    }
                } finally {
                    activeProcessId = null
                    taskDir.deleteRecursively()
                }
            }

            if (!cancelCurrentFlag) {
                val last = _uiState.value
                _uiState.value = last.copy(isDownloading = false, queueRemaining = 0)
            }
            } finally {
                runCatching {
                    if (wakeLock?.isHeld == true) wakeLock.release()
                }
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
            }
        }
    }

    private fun describeEngineActivity(rawLine: String, fallback: String): String {
        val line = rawLine.trim()
        return when {
            line.contains("[Merger]", ignoreCase = true) || line.contains("Merging formats", ignoreCase = true) ->
                "Merging HD video + audio streams with FFmpeg..."
            line.contains("[ExtractAudio]", ignoreCase = true) ->
                "Extracting & converting audio to 192 kbps MP3 with FFmpeg..."
            line.contains("[ffmpeg]", ignoreCase = true) || line.contains("Deleting original file", ignoreCase = true) ->
                "Finalizing media container with FFmpeg..."
            line.contains("[download] Destination:", ignoreCase = true) -> {
                val name = line.substringAfter("Destination:").trim().substringAfterLast('/')
                "Downloading stream: $name"
            }
            line.contains("[download]", ignoreCase = true) && line.contains("%") ->
                "Downloading media: ${line.removePrefix("[download]").trim()}"
            line.contains("[youtube]", ignoreCase = true) ->
                "Fetching YouTube page & player streams..."
            line.contains("[info]", ignoreCase = true) ->
                "Resolving selected format & quality..."
            else -> fallback
        }
    }

    private fun buildRequest(
        task: DownloadTask,
        outDir: File,
        extractorArgs: String? = null,
    ): YoutubeDLRequest {
        val h = task.quality.maxHeight
        val trimTag = if (task.trimStartSec != null && task.trimEndSec != null) {
            " [trim ${formatDuration(task.trimStartSec).replace(":", "m")}s-${formatDuration(task.trimEndSec).replace(":", "m")}s]"
        } else {
            ""
        }
        val modeTag = if (task.streamMode == StreamMode.VIDEO_ONLY) " [no-audio]" else ""
        val outTemplate = "${outDir.absolutePath}/%(title).90B [%(id)s]$modeTag$trimTag.%(ext)s"

        return YoutubeDLRequest(task.url).apply {
            addOption("-o", outTemplate)
            addOption("--no-playlist")
            addOption("--no-cache-dir")
            addOption("--restrict-filenames")
            if (!extractorArgs.isNullOrBlank()) {
                addOption("--extractor-args", extractorArgs)
            }
            when (task.streamMode) {
                StreamMode.VIDEO_AUDIO -> {
                    addOption("-f", "bv*[height<=$h][ext=mp4]+ba[ext=m4a]/bv*[height<=$h]+ba/b[height<=$h]/b")
                    addOption("--merge-output-format", "mp4")
                }
                StreamMode.VIDEO_ONLY -> {
                    addOption("-f", "bv*[height<=$h][ext=mp4]/bv*[height<=$h]/b[height<=$h]")
                }
                StreamMode.AUDIO_ONLY -> {
                    addOption("-f", "ba/b")
                    addOption("-x")
                    addOption("--audio-format", "mp3")
                    addOption("--audio-quality", "192K")
                }
            }
            if (task.trimStartSec != null && task.trimEndSec != null && task.trimEndSec > task.trimStartSec) {
                val startStr = formatDuration(task.trimStartSec)
                val endStr = formatDuration(task.trimEndSec)
                addOption("--download-sections", "*$startStr-$endStr")
                addOption("--force-keyframes-at-cuts")
            }
        }
    }

    private fun buildProgressNotification(text: String, progress: Int, indeterminate: Boolean): Notification {
        val openIntent = Intent(this, MainActivity::class.java)
        val pendingOpen = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val cancelIntent = Intent(this, DownloadService::class.java).apply { action = ACTION_CANCEL_ALL }
        val pendingCancel = PendingIntent.getService(
            this,
            1,
            cancelIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        return NotificationCompat.Builder(this, YTUnlockedApp.DOWNLOAD_CHANNEL_ID)
            .setContentTitle("YT Unlocked")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(pendingOpen)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "Cancel", pendingCancel)
            .setProgress(100, progress, indeterminate)
            .build()
    }

    private fun updateProgressNotification(text: String, progress: Int, indeterminate: Boolean) {
        runCatching {
            val nm = getSystemService(NotificationManager::class.java)
            nm.notify(NOTIF_ID, buildProgressNotification(text, progress, indeterminate))
        }
    }

    private fun notifyDownloadComplete(task: DownloadTask, exported: ExportedMedia) {
        val notifId = COMPLETED_NOTIF_BASE.incrementAndGet()

        val openAppIntent = Intent(this, MainActivity::class.java).apply {
            putExtra(EXTRA_OPEN_DOWNLOADED_TAB, true)
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingApp = PendingIntent.getActivity(
            this,
            notifId * 2,
            openAppIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val playIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(exported.uri, exported.mimeType)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        val pendingPlay = PendingIntent.getActivity(
            this,
            notifId * 2 + 1,
            playIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val sizeTxt = formatFileSize(exported.sizeBytes)
        val kindLabel = if (task.streamMode == StreamMode.AUDIO_ONLY) "Audio Saved (MP3)" else "Video Downloaded"
        val folderLabel = if (task.streamMode == StreamMode.AUDIO_ONLY) "Music/YT Unlocked" else "Movies/YT Unlocked"
        val body = buildString {
            append(task.title)
            if (sizeTxt.isNotEmpty()) append(" • $sizeTxt")
            append(" → $folderLabel")
        }

        val notification = NotificationCompat.Builder(this, YTUnlockedApp.COMPLETED_CHANNEL_ID)
            .setContentTitle(kindLabel)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setAutoCancel(true)
            .setContentIntent(pendingApp)
            .addAction(android.R.drawable.ic_media_play, "Play / Open", pendingPlay)
            .build()

        runCatching {
            val nm = getSystemService(NotificationManager::class.java)
            nm.notify(notifId, notification)
        }
    }

    override fun onDestroy() {
        serviceScope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_ENQUEUE = "com.singedbeet.ytunlocked.ACTION_ENQUEUE"
        const val ACTION_CANCEL_ALL = "com.singedbeet.ytunlocked.ACTION_CANCEL_ALL"
        const val EXTRA_VIDEO_ID = "extra_video_id"
        const val EXTRA_TITLE = "extra_title"
        const val EXTRA_URL = "extra_url"
        const val EXTRA_CHANNEL = "extra_channel"
        const val EXTRA_DURATION_TEXT = "extra_duration_text"
        const val EXTRA_THUMB_URL = "extra_thumb_url"
        const val EXTRA_MODE = "extra_mode"
        const val EXTRA_QUALITY = "extra_quality"
        const val EXTRA_TRIM_START = "extra_trim_start"
        const val EXTRA_TRIM_END = "extra_trim_end"
        const val EXTRA_FROM_COLLECTION = "extra_from_collection"
        const val EXTRA_OPEN_DOWNLOADED_TAB = "extra_open_downloaded_tab"
        private const val NOTIF_ID = 4102
        private val COMPLETED_NOTIF_BASE = AtomicInteger(5000)

        private val _uiState = MutableStateFlow(DownloadUiState())
        val uiState: StateFlow<DownloadUiState> = _uiState

        private val _collectionUpdated = MutableSharedFlow<Unit>(extraBufferCapacity = 8)
        val collectionUpdated: SharedFlow<Unit> = _collectionUpdated

        private val _completedPrompt = MutableStateFlow<CompletedMediaPrompt?>(null)
        val completedPrompt: StateFlow<CompletedMediaPrompt?> = _completedPrompt

        private val _lastCompletedMedia = MutableStateFlow<CompletedMediaPrompt?>(null)
        val lastCompletedMedia: StateFlow<CompletedMediaPrompt?> = _lastCompletedMedia

        fun dismissCompletedPrompt() {
            _completedPrompt.value = null
        }

        fun enqueue(context: Context, task: DownloadTask) {
            val intent = Intent(context, DownloadService::class.java).apply {
                action = ACTION_ENQUEUE
                putExtra(EXTRA_VIDEO_ID, task.videoId)
                putExtra(EXTRA_TITLE, task.title)
                putExtra(EXTRA_URL, task.url)
                putExtra(EXTRA_CHANNEL, task.channel)
                putExtra(EXTRA_DURATION_TEXT, task.durationText)
                putExtra(EXTRA_THUMB_URL, task.thumbnailUrl)
                putExtra(EXTRA_MODE, task.streamMode.name)
                putExtra(EXTRA_QUALITY, task.quality.name)
                putExtra(EXTRA_FROM_COLLECTION, task.fromCollection)
                if (task.trimStartSec != null && task.trimEndSec != null) {
                    putExtra(EXTRA_TRIM_START, task.trimStartSec)
                    putExtra(EXTRA_TRIM_END, task.trimEndSec)
                }
            }
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun cancelAll(context: Context) {
            val intent = Intent(context, DownloadService::class.java).apply { action = ACTION_CANCEL_ALL }
            context.startService(intent)
        }
    }
}

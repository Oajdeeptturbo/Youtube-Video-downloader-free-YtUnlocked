package com.singedbeet.ytunlocked

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.io.File

class YTUnlockedApp : Application() {

    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    lateinit var collectionStore: ToDownloadStore
        private set

    private val _engineReady = MutableStateFlow(false)
    val engineReady: StateFlow<Boolean> = _engineReady

    private val _engineError = MutableStateFlow<String?>(null)
    val engineError: StateFlow<String?> = _engineError

    override fun onCreate() {
        super.onCreate()
        collectionStore = ToDownloadStore(this)
        createNotificationChannel()

        // Clean stale cache artifacts (especially after APK updates) and initialize native engines off main thread.
        appScope.launch {
            purgeStaleCachesOnStartup()
            initNativeEnginesWithRecovery()
        }
    }

    private fun currentBuildStamp(): String {
        return runCatching {
            val info = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                packageManager.getPackageInfo(packageName, PackageManager.PackageInfoFlags.of(0))
            } else {
                @Suppress("DEPRECATION")
                packageManager.getPackageInfo(packageName, 0)
            }
            val code = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode else @Suppress("DEPRECATION") info.versionCode.toLong()
            "${code}_${info.lastUpdateTime}"
        }.getOrDefault("unknown")
    }

    private fun purgeStaleCachesOnStartup() {
        runCatching {
            val prefs = getSharedPreferences("yt_unlocked_meta", Context.MODE_PRIVATE)
            val stamp = currentBuildStamp()
            val prevStamp = prefs.getString("apk_build_stamp", null)
            if (prevStamp != stamp) {
                TerminalLogger.log("cache", "New APK install/update detected ($stamp); clearing stale cache...")
                wipeDirectoryChildren(cacheDir)
                wipeDirectoryChildren(codeCacheDir)
                externalCacheDir?.let { wipeDirectoryChildren(it) }
                prefs.edit().putString("apk_build_stamp", stamp).apply()
            } else {
                // Always clear leftover temp staging folders and orphaned yt-dlp temp files on cold start.
                File(cacheDir, "dl_stage").deleteRecursively()
                cacheDir.listFiles()?.forEach { child ->
                    if (child.name.startsWith("yt-dlp") || child.name.endsWith(".tmp")) {
                        child.deleteRecursively()
                    }
                }
            }
        }.onFailure { err ->
            Log.w("YTUnlockedApp", "Startup cache cleanup skipped", err)
        }
    }

    private fun initNativeEnginesWithRecovery() {
        try {
            TerminalLogger.log("engine", "Initializing native yt-dlp and FFmpeg runtime...")
            cacheDir.mkdirs()
            YoutubeDL.getInstance().init(this@YTUnlockedApp)
            FFmpeg.getInstance().init(this@YTUnlockedApp)
            TerminalLogger.log("engine", "Native yt-dlp & FFmpeg initialized successfully.")
            _engineError.value = null
            _engineReady.value = true
        } catch (firstErr: Throwable) {
            Log.w("YTUnlockedApp", "Engine init failed; resetting cache & retrying once", firstErr)
            TerminalLogger.log("WARN", "Engine init failed (${firstErr.message}); cleaning cache and retrying...")
            runCatching {
                wipeDirectoryChildren(cacheDir)
                File(noBackupFilesDir, "youtubedl-android").deleteRecursively()
                cacheDir.mkdirs()
                YoutubeDL.getInstance().init(this@YTUnlockedApp)
                FFmpeg.getInstance().init(this@YTUnlockedApp)
                TerminalLogger.log("engine", "Native engine recovered cleanly after cache reset.")
                _engineError.value = null
                _engineReady.value = true
            }.onFailure { secondErr ->
                Log.e("YTUnlockedApp", "Failed to initialize native yt-dlp/ffmpeg after recovery", secondErr)
                TerminalLogger.log("ERROR", "Engine init failed: ${secondErr.message ?: secondErr.javaClass.simpleName}")
                _engineError.value = secondErr.message ?: "Failed to initialize native engine."
            }
        }
    }

    fun clearAppCacheNow(): Long {
        var freedBytes = 0L
        freedBytes += measureAndWipe(cacheDir)
        freedBytes += externalCacheDir?.let { measureAndWipe(it) } ?: 0L
        runCatching { cacheDir.mkdirs() }
        YouTubeSearchRepository.clearCache()
        TerminalLogger.log("cache", "Cleared app cache (${formatFileSize(freedBytes)} reclaimed).")
        return freedBytes
    }

    private fun wipeDirectoryChildren(dir: File?) {
        if (dir == null || !dir.exists()) return
        dir.listFiles()?.forEach { it.deleteRecursively() }
    }

    private fun measureAndWipe(dir: File?): Long {
        if (dir == null || !dir.exists()) return 0L
        var bytes = 0L
        fun sum(f: File) {
            if (f.isDirectory) {
                f.listFiles()?.forEach(::sum)
            } else {
                bytes += f.length()
            }
        }
        sum(dir)
        wipeDirectoryChildren(dir)
        return bytes
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            val progressChannel = NotificationChannel(
                DOWNLOAD_CHANNEL_ID,
                "YT Unlocked Downloads",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Ongoing video and audio download progress"
            }
            val completeChannel = NotificationChannel(
                COMPLETED_CHANNEL_ID,
                "Completed Downloads",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Alerts when a video or audio download finishes"
            }
            nm.createNotificationChannel(progressChannel)
            nm.createNotificationChannel(completeChannel)
        }
    }

    companion object {
        const val DOWNLOAD_CHANNEL_ID = "yt_unlocked_downloads"
        const val COMPLETED_CHANNEL_ID = "yt_unlocked_completed"
    }
}

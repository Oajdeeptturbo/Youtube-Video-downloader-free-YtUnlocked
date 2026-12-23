package com.singedbeet.ytunlocked

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

class MainViewModel(application: Application) : AndroidViewModel(application) {

    private val app = application as YTUnlockedApp
    private val store = app.collectionStore

    val engineReady: StateFlow<Boolean> = app.engineReady
    val downloadState: StateFlow<DownloadUiState> = DownloadService.uiState
    val completedPrompt: StateFlow<CompletedMediaPrompt?> = DownloadService.completedPrompt
    val lastCompletedMedia: StateFlow<CompletedMediaPrompt?> = DownloadService.lastCompletedMedia

    private val _activeTab = MutableStateFlow(0) // 0 = Search, 1 = To Download
    val activeTab: StateFlow<Int> = _activeTab

    private val _searchQuery = MutableStateFlow("")
    val searchQuery: StateFlow<String> = _searchQuery

    private val _isSearching = MutableStateFlow(false)
    val isSearching: StateFlow<Boolean> = _isSearching

    private val _searchError = MutableStateFlow<String?>(null)
    val searchError: StateFlow<String?> = _searchError

    private val _searchResults = MutableStateFlow<List<VideoItem>>(emptyList())
    val searchResults: StateFlow<List<VideoItem>> = _searchResults

    private val _selectedVideo = MutableStateFlow<VideoItem?>(null)
    val selectedVideo: StateFlow<VideoItem?> = _selectedVideo

    private val _sharedSheetVideo = MutableStateFlow<VideoItem?>(null)
    val sharedSheetVideo: StateFlow<VideoItem?> = _sharedSheetVideo

    private val _isResolvingShared = MutableStateFlow(false)
    val isResolvingShared: StateFlow<Boolean> = _isResolvingShared

    private val _collectionItems = MutableStateFlow<List<CollectionEntry>>(emptyList())
    val collectionItems: StateFlow<List<CollectionEntry>> = _collectionItems

    private val _downloadedItems = MutableStateFlow<List<DownloadedEntry>>(emptyList())
    val downloadedItems: StateFlow<List<DownloadedEntry>> = _downloadedItems

    private val _streamMode = MutableStateFlow(StreamMode.VIDEO_AUDIO)
    val streamMode: StateFlow<StreamMode> = _streamMode

    private val _quality = MutableStateFlow(VideoQuality.FHD_1080)
    val quality: StateFlow<VideoQuality> = _quality

    private val _trimEnabled = MutableStateFlow(false)
    val trimEnabled: StateFlow<Boolean> = _trimEnabled

    private val _trimStartSec = MutableStateFlow(0L)
    val trimStartSec: StateFlow<Long> = _trimStartSec

    private val _trimEndSec = MutableStateFlow(60L)
    val trimEndSec: StateFlow<Long> = _trimEndSec

    private val _toastMessage = MutableStateFlow<String?>(null)
    val toastMessage: StateFlow<String?> = _toastMessage

    // Hidden natively by default; toggled via App Options
    private val _showTerminal = MutableStateFlow(false)
    val showTerminal: StateFlow<Boolean> = _showTerminal

    val terminalLines: StateFlow<List<String>> = TerminalLogger.lines

    private val _updateChannel = MutableStateFlow(UpdateChannelOption.STABLE)
    val updateChannel: StateFlow<UpdateChannelOption> = _updateChannel

    private val _engineVersions = MutableStateFlow(EngineVersions())
    val engineVersions: StateFlow<EngineVersions> = _engineVersions

    private val _pendingUpdatePrompt = MutableStateFlow<PendingUpdatePrompt?>(null)
    val pendingUpdatePrompt: StateFlow<PendingUpdatePrompt?> = _pendingUpdatePrompt

    private val _isCheckingUpdates = MutableStateFlow(false)
    val isCheckingUpdates: StateFlow<Boolean> = _isCheckingUpdates

    private val _isUpdatingEngine = MutableStateFlow(false)
    val isUpdatingEngine: StateFlow<Boolean> = _isUpdatingEngine

    private var searchJob: Job? = null
    private var shareResolveJob: Job? = null
    private var shareSessionId = 0L
    private var autoCheckDone = false

    init {
        refreshCollection()
        refreshDownloads()
        viewModelScope.launch(Dispatchers.IO) {
            YouTubeSearchRepository.warmup()
        }
        viewModelScope.launch {
            DownloadService.collectionUpdated.collect {
                refreshCollection()
                refreshDownloads()
            }
        }
        viewModelScope.launch {
            app.engineReady.collect { ready ->
                if (ready && !autoCheckDone) {
                    autoCheckDone = true
                    checkForEngineUpdates(autoTriggered = true)
                }
            }
        }
    }

    fun setShowTerminal(enabled: Boolean) {
        _showTerminal.value = enabled
        TerminalLogger.log("ui", if (enabled) "Terminal view enabled." else "Terminal view hidden.")
    }

    fun clearTerminal() {
        TerminalLogger.clear()
    }

    fun clearAppCache() {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { app.clearAppCacheNow() }
                .onSuccess { bytes ->
                    val label = formatFileSize(bytes).ifBlank { "0 KB" }
                    _toastMessage.value = "Cleared app cache ($label freed)."
                }
                .onFailure { err ->
                    _toastMessage.value = "Cache clear skipped: ${err.message}"
                }
        }
    }

    fun setUpdateChannel(channel: UpdateChannelOption) {
        _updateChannel.value = channel
    }

    fun checkForEngineUpdates(autoTriggered: Boolean = false) {
        if (_isCheckingUpdates.value || _isUpdatingEngine.value) return
        if (!app.engineReady.value) {
            if (!autoTriggered) {
                _toastMessage.value = "Engine is still warming up—try again in a moment."
            }
            return
        }
        _isCheckingUpdates.value = true
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val (versions, prompt) = EngineUpdater.checkForUpdates(app, _updateChannel.value)
                _engineVersions.value = versions
                if (prompt != null) {
                    _pendingUpdatePrompt.value = prompt
                } else if (!autoTriggered) {
                    _toastMessage.value = versions.statusNote
                }
            } catch (t: Throwable) {
                TerminalLogger.log("ERROR", "Update check failed: ${t.message}")
                if (!autoTriggered) {
                    _toastMessage.value = "Update check failed: ${t.message}"
                }
            } finally {
                _isCheckingUpdates.value = false
            }
        }
    }

    fun approveEngineUpdate() {
        val channel = _pendingUpdatePrompt.value?.channel ?: _updateChannel.value
        _pendingUpdatePrompt.value = null
        if (_isUpdatingEngine.value) return
        _isUpdatingEngine.value = true
        _toastMessage.value = "Updating yt-dlp (${channel.label})..."
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val (_, message) = EngineUpdater.installYtDlpUpdate(app, channel)
                val (versions, _) = EngineUpdater.checkForUpdates(app, channel)
                _engineVersions.value = versions
                _toastMessage.value = message
            } catch (t: Throwable) {
                TerminalLogger.log("ERROR", "Update install failed: ${t.message}")
                _toastMessage.value = "Update failed: ${t.message}"
            } finally {
                _isUpdatingEngine.value = false
            }
        }
    }

    fun dismissUpdatePrompt() {
        _pendingUpdatePrompt.value = null
    }

    fun dismissCompletedPrompt() {
        DownloadService.dismissCompletedPrompt()
    }

    fun setActiveTab(tab: Int) {
        _activeTab.value = tab
    }

    fun setSearchQuery(q: String) {
        _searchQuery.value = q
    }

    fun setStreamMode(mode: StreamMode) {
        _streamMode.value = mode
    }

    fun setQuality(q: VideoQuality) {
        _quality.value = q
    }

    fun setTrimEnabled(enabled: Boolean) {
        _trimEnabled.value = enabled
    }

    fun setTrimBounds(startSec: Long, endSec: Long) {
        _trimStartSec.value = startSec.coerceAtLeast(0L)
        _trimEndSec.value = endSec.coerceAtLeast(_trimStartSec.value + 1L)
    }

    fun clearToast() {
        _toastMessage.value = null
    }

    fun clearSearchError() {
        _searchError.value = null
    }

    fun selectVideo(item: VideoItem) {
        _selectedVideo.value = item
        val maxDur = (item.durationSeconds ?: 300L).coerceAtLeast(2L)
        _trimStartSec.value = 0L
        _trimEndSec.value = maxDur
    }

    fun search(queryOverride: String? = null) {
        val q = (queryOverride ?: _searchQuery.value).trim()
        if (q.isEmpty()) return
        _searchQuery.value = q
        _searchError.value = null
        _isSearching.value = true
        searchJob?.cancel()
        searchJob = viewModelScope.launch(Dispatchers.IO) {
            try {
                val items = YouTubeSearchRepository.searchOrResolve(q, maxResults = 15)
                _searchResults.value = items
                if (items.isNotEmpty()) {
                    selectVideo(items.first())
                }
            } catch (t: Throwable) {
                _searchError.value = t.message ?: "Search failed."
            } finally {
                _isSearching.value = false
            }
        }
    }

    fun handleIncomingShareText(sharedText: String?) {
        val url = extractSharedUrl(sharedText) ?: return
        shareSessionId += 1L
        val session = shareSessionId
        shareResolveJob?.cancel()
        _isResolvingShared.value = true
        val vid = extractYoutubeId(url)
        _sharedSheetVideo.value = VideoItem(
            videoId = vid,
            title = "Loading video details...",
            url = url,
            channel = "YouTube",
            durationSeconds = null,
            durationText = "...",
            viewsText = "",
            thumbnailUrl = "https://i.ytimg.com/vi/$vid/hqdefault.jpg",
        )
        shareResolveJob = viewModelScope.launch(Dispatchers.IO) {
            try {
                val resolved = YouTubeSearchRepository.resolveQuickSingle(url)
                // Only update if user hasn't already dismissed / started downloading this share sheet.
                if (session == shareSessionId && _sharedSheetVideo.value != null) {
                    _sharedSheetVideo.value = resolved
                    val maxDur = (resolved.durationSeconds ?: 300L).coerceAtLeast(2L)
                    _trimStartSec.value = 0L
                    _trimEndSec.value = maxDur
                }
            } finally {
                if (session == shareSessionId) {
                    _isResolvingShared.value = false
                }
            }
        }
    }

    fun dismissSharedSheet() {
        shareSessionId += 1L
        shareResolveJob?.cancel()
        shareResolveJob = null
        _isResolvingShared.value = false
        _sharedSheetVideo.value = null
    }

    fun refreshCollection() {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { _collectionItems.value = store.getAll() }
                .onFailure { TerminalLogger.log("ERROR", "Failed loading To Download list: ${it.message}") }
        }
    }

    fun saveToCollection(item: VideoItem) {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching {
                store.upsert(item, SavedStatus.SAVED)
                _collectionItems.value = store.getAll()
                _toastMessage.value = "Saved '${item.title}' to To Download"
            }.onFailure {
                _toastMessage.value = "Failed to save item: ${it.message}"
            }
        }
    }

    fun removeFromCollection(id: Long) {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching {
                store.deleteById(id)
                _collectionItems.value = store.getAll()
            }
        }
    }

    fun clearDownloadedFromCollection() {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching {
                store.clearDownloaded()
                _collectionItems.value = store.getAll()
            }
        }
    }

    fun refreshDownloads() {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { _downloadedItems.value = store.getAllDownloaded() }
                .onFailure { TerminalLogger.log("ERROR", "Failed loading downloads: ${it.message}") }
        }
    }

    fun removeDownloadedItem(id: Long) {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching {
                store.deleteDownloadedById(id)
                _downloadedItems.value = store.getAllDownloaded()
            }
        }
    }

    fun importPlaylistToCollection(playlistUrl: String) {
        val clean = playlistUrl.trim()
        if (clean.isEmpty()) return
        _toastMessage.value = "Importing playlist into To Download..."
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val items = YouTubeSearchRepository.searchOrResolve(clean, maxResults = 50)
                items.forEach { store.upsert(it, SavedStatus.SAVED) }
                _collectionItems.value = store.getAll()
                _toastMessage.value = "Added ${items.size} video(s) to To Download"
            } catch (t: Throwable) {
                _toastMessage.value = "Import failed: ${t.message}"
            }
        }
    }

    fun startDownload(
        item: VideoItem,
        fromCollection: Boolean = false,
        respectTrim: Boolean = true,
    ) {
        if (!app.engineReady.value) {
            _toastMessage.value = "Native yt-dlp engine is still warming up—try again in 1 second."
            return
        }
        val trimStart = if (respectTrim && _trimEnabled.value) _trimStartSec.value else null
        val trimEnd = if (respectTrim && _trimEnabled.value) _trimEndSec.value else null
        if (trimStart != null && trimEnd != null && trimEnd <= trimStart) {
            _toastMessage.value = "Trim End time must be greater than Start time."
            return
        }

        if (fromCollection) {
            store.updateStatus(item.videoId, SavedStatus.QUEUED)
            refreshCollection()
        }

        DownloadService.enqueue(
            context = app,
            task = DownloadTask(
                videoId = item.videoId,
                title = item.title,
                url = item.url,
                channel = item.channel,
                durationText = item.durationText,
                thumbnailUrl = item.thumbnailUrl,
                streamMode = _streamMode.value,
                quality = _quality.value,
                trimStartSec = trimStart,
                trimEndSec = trimEnd,
                fromCollection = fromCollection,
            ),
        )
        _toastMessage.value = "Queued: ${item.title}"
    }

    fun downloadAllFromCollection() {
        if (!app.engineReady.value) {
            _toastMessage.value = "Native yt-dlp engine is still warming up—try again in 1 second."
            return
        }
        val pending = _collectionItems.value.filter { it.status != SavedStatus.DOWNLOADED }
        if (pending.isEmpty()) {
            _toastMessage.value = "No pending videos in To Download."
            return
        }
        pending.forEach { entry ->
            store.updateStatus(entry.videoId, SavedStatus.QUEUED)
            DownloadService.enqueue(
                context = app,
                task = DownloadTask(
                    videoId = entry.videoId,
                    title = entry.title,
                    url = entry.url,
                    channel = entry.channel,
                    durationText = entry.durationText,
                    thumbnailUrl = entry.thumbnailUrl,
                    streamMode = _streamMode.value,
                    quality = _quality.value,
                    trimStartSec = null,
                    trimEndSec = null,
                    fromCollection = true,
                ),
            )
        }
        refreshCollection()
        _toastMessage.value = "Queued ${pending.size} video(s) from To Download"
    }

    fun cancelDownloads() {
        DownloadService.cancelAll(app)
    }
}

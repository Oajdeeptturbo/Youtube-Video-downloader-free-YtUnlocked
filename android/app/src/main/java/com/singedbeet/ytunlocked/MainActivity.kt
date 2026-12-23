package com.singedbeet.ytunlocked

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.BookmarkAdded
import androidx.compose.material.icons.filled.BugReport
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.PlaylistAdd
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material.icons.filled.Update
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.RangeSlider
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat

class MainActivity : ComponentActivity() {

    private val viewModel: MainViewModel by viewModels()

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestAppPermissions()
        handleIntent(intent)

        setContent {
            YTUnlockedTheme {
                YTUnlockedScreen(viewModel = viewModel)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        if (intent == null) return
        if (intent.getBooleanExtra(DownloadService.EXTRA_OPEN_DOWNLOADED_TAB, false)) {
            viewModel.setActiveTab(2)
            intent.removeExtra(DownloadService.EXTRA_OPEN_DOWNLOADED_TAB)
        }
        val fromRecents = (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0
        if (!fromRecents && intent.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT)
            // Consume share intent immediately so rotation/notification/reopen never re-triggers the popup.
            intent.action = Intent.ACTION_MAIN
            intent.removeExtra(Intent.EXTRA_TEXT)
            viewModel.handleIncomingShareText(shared)
        }
    }

    private fun requestAppPermissions() {
        val needed = mutableListOf<String>()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            needed += Manifest.permission.POST_NOTIFICATIONS
        }
        if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.P &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED
        ) {
            needed += Manifest.permission.WRITE_EXTERNAL_STORAGE
        }
        if (needed.isNotEmpty()) {
            permissionLauncher.launch(needed.toTypedArray())
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun YTUnlockedScreen(viewModel: MainViewModel) {
    val engineReady by viewModel.engineReady.collectAsState()
    val downloadState by viewModel.downloadState.collectAsState()
    val completedPrompt by viewModel.completedPrompt.collectAsState()
    val lastCompletedMedia by viewModel.lastCompletedMedia.collectAsState()
    val activeTab by viewModel.activeTab.collectAsState()
    val query by viewModel.searchQuery.collectAsState()
    val isSearching by viewModel.isSearching.collectAsState()
    val searchError by viewModel.searchError.collectAsState()
    val searchResults by viewModel.searchResults.collectAsState()
    val selectedVideo by viewModel.selectedVideo.collectAsState()
    val sharedVideo by viewModel.sharedSheetVideo.collectAsState()
    val isResolvingShared by viewModel.isResolvingShared.collectAsState()
    val collectionItems by viewModel.collectionItems.collectAsState()
    val downloadedItems by viewModel.downloadedItems.collectAsState()
    val streamMode by viewModel.streamMode.collectAsState()
    val quality by viewModel.quality.collectAsState()
    val trimEnabled by viewModel.trimEnabled.collectAsState()
    val trimStart by viewModel.trimStartSec.collectAsState()
    val trimEnd by viewModel.trimEndSec.collectAsState()
    val toastMsg by viewModel.toastMessage.collectAsState()
    val showTerminal by viewModel.showTerminal.collectAsState()
    val terminalLines by viewModel.terminalLines.collectAsState()
    val updateChannel by viewModel.updateChannel.collectAsState()
    val engineVersions by viewModel.engineVersions.collectAsState()
    val pendingUpdatePrompt by viewModel.pendingUpdatePrompt.collectAsState()
    val isCheckingUpdates by viewModel.isCheckingUpdates.collectAsState()
    val isUpdatingEngine by viewModel.isUpdatingEngine.collectAsState()

    var showBetaBanner by remember { mutableStateOf(true) }
    var showStudioSheet by remember { mutableStateOf(false) }
    var showImportDialog by remember { mutableStateOf(false) }
    var showOptionsSheet by remember { mutableStateOf(false) }
    val snackbarHostState = remember { SnackbarHostState() }
    val activity = LocalContext.current as? Activity

    // Prevent the screen from auto-turning off while any download is actively running.
    DisposableEffect(activity, downloadState.isDownloading) {
        val win = activity?.window
        if (win != null && downloadState.isDownloading) {
            win.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        onDispose {
            win?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    LaunchedEffect(toastMsg) {
        toastMsg?.let {
            snackbarHostState.showSnackbar(it)
            viewModel.clearToast()
        }
    }

    LaunchedEffect(searchError) {
        searchError?.let {
            snackbarHostState.showSnackbar(it)
            viewModel.clearSearchError()
        }
    }

    Scaffold(
        containerColor = YTColors.BgRoot,
        snackbarHost = { SnackbarHost(snackbarHostState) },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            // Top Brand Header
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = Color(0xFF0E131D),
                border = BorderStroke(1.dp, YTColors.BorderMuted),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Image(
                        painter = painterResource(id = R.mipmap.ic_launcher),
                        contentDescription = null,
                        modifier = Modifier.size(28.dp),
                    )
                    Spacer(Modifier.width(8.dp))
                    Box(
                        modifier = Modifier
                            .background(
                                Brush.linearGradient(listOf(YTColors.Crimson, YTColors.CrimsonDark)),
                                RoundedCornerShape(7.dp),
                            )
                            .padding(horizontal = 8.dp, vertical = 3.dp)
                    ) {
                        Text("YT", color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.ExtraBold)
                    }
                    Spacer(Modifier.width(6.dp))
                    Text(
                        "UNLOCKED",
                        color = YTColors.Gold,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.ExtraBold,
                        letterSpacing = 1.sp,
                    )
                    Spacer(Modifier.weight(1f))
                    Surface(
                        shape = RoundedCornerShape(9.dp),
                        color = if (engineReady && !isUpdatingEngine) Color(0xFF0F392B) else Color(0xFF3B280D),
                        border = BorderStroke(
                            1.dp,
                            if (engineReady && !isUpdatingEngine) YTColors.Emerald else YTColors.GoldDark
                        ),
                    ) {
                        Text(
                            text = when {
                                isUpdatingEngine -> "Updating..."
                                engineReady -> "FFmpeg Ready"
                                else -> "Loading Engine..."
                            },
                            color = if (engineReady && !isUpdatingEngine) Color(0xFF6EE7B7) else Color(0xFFFCD34D),
                            fontSize = 10.5.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                    Spacer(Modifier.width(6.dp))
                    Surface(
                        shape = RoundedCornerShape(9.dp),
                        color = if (showOptionsSheet || showTerminal) Color(0xFF192438) else YTColors.BgSubPanel,
                        border = BorderStroke(
                            1.dp,
                            if (engineVersions.ytDlpUpdateAvailable) YTColors.Gold else YTColors.BorderMuted
                        ),
                        modifier = Modifier.clickable { showOptionsSheet = true },
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Default.Settings,
                                contentDescription = "Options",
                                tint = if (engineVersions.ytDlpUpdateAvailable) YTColors.Gold else YTColors.TextPrimary,
                                modifier = Modifier.size(14.dp),
                            )
                            Spacer(Modifier.width(4.dp))
                            Text(
                                text = if (engineVersions.ytDlpUpdateAvailable) "Options •" else "Options",
                                color = if (engineVersions.ytDlpUpdateAvailable) YTColors.Gold else YTColors.TextPrimary,
                                fontSize = 10.5.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }
            }

            if (showBetaBanner) {
                BetaNoticeBanner(onDismiss = { showBetaBanner = false })
            }

            // Tab Switcher (Search | To Download | Downloaded)
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                BubbleChip(
                    title = "Search",
                    selected = activeTab == 0,
                    accentStart = YTColors.Crimson,
                    accentEnd = YTColors.CrimsonDark,
                    onClick = { viewModel.setActiveTab(0) },
                    modifier = Modifier.weight(1f),
                )
                BubbleChip(
                    title = "To Download (${collectionItems.size})",
                    selected = activeTab == 1,
                    accentStart = YTColors.Gold,
                    accentEnd = YTColors.GoldDark,
                    onClick = { viewModel.setActiveTab(1) },
                    modifier = Modifier.weight(1.25f),
                )
                BubbleChip(
                    title = "Downloaded (${downloadedItems.size})",
                    selected = activeTab == 2,
                    accentStart = YTColors.Cyan,
                    accentEnd = YTColors.CyanDark,
                    onClick = { viewModel.setActiveTab(2) },
                    modifier = Modifier.weight(1.25f),
                )
            }

            // Active Tab Content
            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                when (activeTab) {
                    0 -> SearchTabContent(
                        query = query,
                        isSearching = isSearching,
                        results = searchResults,
                        selectedVideo = selectedVideo,
                        onQueryChange = viewModel::setSearchQuery,
                        onSearch = { viewModel.search() },
                        onSelectVideo = {
                            viewModel.selectVideo(it)
                            showStudioSheet = true
                        },
                        onSaveToDownload = viewModel::saveToCollection,
                    )
                    1 -> ToDownloadTabContent(
                        items = collectionItems,
                        onDownloadOne = { entry ->
                            viewModel.startDownload(
                                item = VideoItem(
                                    videoId = entry.videoId,
                                    title = entry.title,
                                    url = entry.url,
                                    channel = entry.channel,
                                    durationSeconds = entry.durationSeconds,
                                    durationText = entry.durationText,
                                    viewsText = "",
                                    thumbnailUrl = entry.thumbnailUrl,
                                ),
                                fromCollection = true,
                                respectTrim = false,
                            )
                        },
                        onDownloadAll = viewModel::downloadAllFromCollection,
                        onRemove = viewModel::removeFromCollection,
                        onClearDone = viewModel::clearDownloadedFromCollection,
                        onOpenImport = { showImportDialog = true },
                        onOpenOptions = { entry ->
                            val v = VideoItem(
                                videoId = entry.videoId,
                                title = entry.title,
                                url = entry.url,
                                channel = entry.channel,
                                durationSeconds = entry.durationSeconds,
                                durationText = entry.durationText,
                                viewsText = "",
                                thumbnailUrl = entry.thumbnailUrl,
                            )
                            viewModel.selectVideo(v)
                            showStudioSheet = true
                        },
                    )
                    else -> DownloadedTabContent(
                        items = downloadedItems,
                        onRemove = viewModel::removeDownloadedItem,
                    )
                }
            }

            if (showTerminal) {
                TerminalOutputCard(
                    lines = terminalLines,
                    onClear = viewModel::clearTerminal,
                    onHide = { viewModel.setShowTerminal(false) },
                )
            }

            // Bottom Download Status + Watermark Footer
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = YTColors.BgPanel,
                border = BorderStroke(1.dp, YTColors.BorderMuted),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = downloadState.statusText,
                                color = YTColors.TextPrimary,
                                fontSize = 12.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (downloadState.metricsText.isNotBlank()) {
                                Text(
                                    text = downloadState.metricsText + if (downloadState.queueRemaining > 0) " • +${downloadState.queueRemaining} queued" else "",
                                    color = YTColors.Gold,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                        }
                        if (downloadState.isDownloading) {
                            OutlinedButton(
                                onClick = viewModel::cancelDownloads,
                                border = BorderStroke(1.dp, YTColors.Crimson),
                                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                            ) {
                                Text("Cancel", color = Color(0xFFFDA4AF), fontSize = 11.5.sp)
                            }
                        } else if (lastCompletedMedia != null) {
                            val recent = lastCompletedMedia!!
                            val barCtx = LocalContext.current
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                OutlinedButton(
                                    onClick = { openExportedMedia(barCtx, recent.contentUri, recent.mimeType) },
                                    border = BorderStroke(1.dp, YTColors.Emerald),
                                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                                    modifier = Modifier.height(32.dp),
                                ) {
                                    Icon(Icons.Default.PlayArrow, contentDescription = null, tint = YTColors.Emerald, modifier = Modifier.size(14.dp))
                                    Spacer(Modifier.width(3.dp))
                                    Text("Open", color = YTColors.Emerald, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                                }
                                OutlinedButton(
                                    onClick = { shareExportedMedia(barCtx, recent.contentUri, recent.mimeType) },
                                    border = BorderStroke(1.dp, YTColors.Cyan),
                                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 2.dp),
                                    modifier = Modifier.height(32.dp),
                                ) {
                                    Icon(Icons.Default.Share, contentDescription = null, tint = YTColors.Cyan, modifier = Modifier.size(13.dp))
                                    Spacer(Modifier.width(3.dp))
                                    Text("Share", color = YTColors.Cyan, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                                }
                            }
                        }
                    }
                    GradientProgressBar(fraction = downloadState.progressFraction)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        val activityColor = when {
                            downloadState.detailText.startsWith("Failed", ignoreCase = true) -> YTColors.Crimson
                            downloadState.detailText.startsWith("Completed", ignoreCase = true) -> YTColors.Emerald
                            downloadState.isDownloading -> YTColors.Cyan
                            else -> YTColors.TextSecondary
                        }
                        Text(
                            text = downloadState.detailText,
                            color = activityColor,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        if (downloadState.isDownloading) {
                            Spacer(Modifier.width(8.dp))
                            Surface(
                                shape = RoundedCornerShape(6.dp),
                                color = Color(0xFF102030),
                                border = BorderStroke(1.dp, YTColors.CyanDark),
                            ) {
                                Text(
                                    text = "Screen On",
                                    color = YTColors.Cyan,
                                    fontSize = 9.5.sp,
                                    fontWeight = FontWeight.Bold,
                                    modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                )
                            }
                        }
                    }
                    val footerContext = LocalContext.current
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "© SingedBeet || Oajdept Turbo",
                            color = YTColors.TextMuted,
                            fontSize = 10.5.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.weight(1f),
                        )
                        Text(
                            text = "Go to GitHub ↗",
                            color = YTColors.Cyan,
                            fontSize = 10.5.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.clickable {
                                openExternalUrl(footerContext, GITHUB_REPO_URL)
                            },
                        )
                    }
                }
            }
        }
    }

    // Studio Sheet for Selected Video (from Search or Collection)
    val studioTarget = selectedVideo
    if (showStudioSheet && studioTarget != null) {
        ModalBottomSheet(
            onDismissRequest = { showStudioSheet = false },
            containerColor = YTColors.BgPanel,
        ) {
            DownloadStudioSheetContent(
                video = studioTarget,
                isResolving = false,
                streamMode = streamMode,
                quality = quality,
                trimEnabled = trimEnabled,
                trimStartSec = trimStart,
                trimEndSec = trimEnd,
                onModeChange = viewModel::setStreamMode,
                onQualityChange = viewModel::setQuality,
                onTrimToggle = viewModel::setTrimEnabled,
                onTrimChange = viewModel::setTrimBounds,
                onDownloadNow = {
                    viewModel.startDownload(studioTarget, fromCollection = false, respectTrim = true)
                    showStudioSheet = false
                },
                onSaveToCollection = {
                    viewModel.saveToCollection(studioTarget)
                    showStudioSheet = false
                },
            )
        }
    }

    // Shared-from-YouTube Action Sheet
    val sharedTarget = sharedVideo
    if (sharedTarget != null) {
        ModalBottomSheet(
            onDismissRequest = viewModel::dismissSharedSheet,
            containerColor = YTColors.BgPanel,
        ) {
            DownloadStudioSheetContent(
                video = sharedTarget,
                isResolving = isResolvingShared,
                streamMode = streamMode,
                quality = quality,
                trimEnabled = trimEnabled,
                trimStartSec = trimStart,
                trimEndSec = trimEnd,
                onModeChange = viewModel::setStreamMode,
                onQualityChange = viewModel::setQuality,
                onTrimToggle = viewModel::setTrimEnabled,
                onTrimChange = viewModel::setTrimBounds,
                onDownloadNow = {
                    viewModel.startDownload(sharedTarget, fromCollection = false, respectTrim = true)
                    viewModel.dismissSharedSheet()
                },
                onSaveToCollection = {
                    viewModel.saveToCollection(sharedTarget)
                    viewModel.setActiveTab(1)
                    viewModel.dismissSharedSheet()
                },
            )
        }
    }

    if (showImportDialog) {
        var playlistUrl by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showImportDialog = false },
            containerColor = YTColors.BgPanel,
            title = { Text("Import YouTube Playlist", color = YTColors.TextPrimary) },
            text = {
                OutlinedTextField(
                    value = playlistUrl,
                    onValueChange = { playlistUrl = it },
                    placeholder = { Text("Paste public/unlisted YouTube playlist URL") },
                    singleLine = true,
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = YTColors.Gold,
                        unfocusedBorderColor = YTColors.BorderMuted,
                        focusedTextColor = YTColors.TextPrimary,
                        unfocusedTextColor = YTColors.TextPrimary,
                    ),
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        viewModel.importPlaylistToCollection(playlistUrl)
                        showImportDialog = false
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
                ) { Text("Import") }
            },
            dismissButton = {
                TextButton(onClick = { showImportDialog = false }) { Text("Cancel") }
            },
        )
    }

    if (showOptionsSheet) {
        ModalBottomSheet(
            onDismissRequest = { showOptionsSheet = false },
            containerColor = YTColors.BgPanel,
        ) {
            AppOptionsSheetContent(
                showTerminal = showTerminal,
                onToggleTerminal = viewModel::setShowTerminal,
                updateChannel = updateChannel,
                onSelectChannel = viewModel::setUpdateChannel,
                engineVersions = engineVersions,
                isCheckingUpdates = isCheckingUpdates,
                isUpdatingEngine = isUpdatingEngine,
                onCheckUpdates = { viewModel.checkForEngineUpdates(autoTriggered = false) },
                onClearCache = viewModel::clearAppCache,
            )
        }
    }

    val prompt = pendingUpdatePrompt
    if (prompt != null) {
        AlertDialog(
            onDismissRequest = viewModel::dismissUpdatePrompt,
            containerColor = YTColors.BgPanel,
            title = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.Update, contentDescription = null, tint = YTColors.Gold)
                    Spacer(Modifier.width(8.dp))
                    Text("Engine Update Available", color = YTColors.TextPrimary, fontWeight = FontWeight.Bold)
                }
            },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = "A newer yt-dlp runtime is available on the ${prompt.channel.label} channel. Older versions can cause YouTube extraction errors.",
                        color = YTColors.TextSecondary,
                        fontSize = 13.sp,
                    )
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = YTColors.BgSubPanel,
                        border = BorderStroke(1.dp, YTColors.BorderMuted),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("yt-dlp installed: ${prompt.currentYtDlp}", color = YTColors.TextPrimary, fontSize = 12.sp)
                            Text("yt-dlp available: ${prompt.latestYtDlp}", color = YTColors.Gold, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            Text("FFmpeg installed: ${prompt.ffmpegInstalled}", color = YTColors.Cyan, fontSize = 11.5.sp)
                            if (prompt.ffmpegBundleUpdateAvailable && prompt.latestFfmpegBundleTag != null) {
                                Text(
                                    "FFmpeg native module upstream (${prompt.latestFfmpegBundleTag}) requires an APK rebuild; yt-dlp updates live right now.",
                                    color = YTColors.TextMuted,
                                    fontSize = 11.sp,
                                )
                            }
                        }
                    }
                    Text(
                        text = "Allow YT Unlocked to download and update yt-dlp now?",
                        color = YTColors.TextPrimary,
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = viewModel::approveEngineUpdate,
                    colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
                ) {
                    Text("Allow & Update", color = Color.White, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = viewModel::dismissUpdatePrompt) {
                    Text("Later", color = YTColors.TextSecondary)
                }
            },
        )
    }

    val doneMedia = completedPrompt
    if (doneMedia != null) {
        val dialogCtx = LocalContext.current
        val sizeStr = formatFileSize(doneMedia.sizeBytes)
        AlertDialog(
            onDismissRequest = viewModel::dismissCompletedPrompt,
            containerColor = YTColors.BgPanel,
            title = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Default.CheckCircle, contentDescription = null, tint = YTColors.Emerald)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = if (doneMedia.isAudioOnly) "Audio Download Complete" else "Video Download Complete",
                        color = YTColors.TextPrimary,
                        fontWeight = FontWeight.Bold,
                        fontSize = 16.sp,
                    )
                }
            },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (doneMedia.thumbnailUrl.isNotBlank()) {
                        VideoThumbnail(
                            url = doneMedia.thumbnailUrl,
                            modifier = Modifier.fillMaxWidth().height(145.dp),
                        )
                    }
                    Text(
                        text = doneMedia.title,
                        color = YTColors.TextPrimary,
                        fontSize = 13.5.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        text = buildString {
                            if (sizeStr.isNotEmpty()) append("$sizeStr • ")
                            append(if (doneMedia.isAudioOnly) "MP3 → Music/YT Unlocked" else "MP4 → Movies/YT Unlocked")
                        },
                        color = YTColors.Gold,
                        fontSize = 11.5.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Button(
                            onClick = {
                                openExportedMedia(dialogCtx, doneMedia.contentUri, doneMedia.mimeType)
                                viewModel.dismissCompletedPrompt()
                            },
                            colors = ButtonDefaults.buttonColors(containerColor = YTColors.Emerald),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Default.PlayArrow, contentDescription = null, tint = Color.Black, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(
                                text = if (doneMedia.isAudioOnly) "Play" else "Open Video",
                                color = Color.Black,
                                fontWeight = FontWeight.ExtraBold,
                                fontSize = 12.5.sp,
                            )
                        }
                        OutlinedButton(
                            onClick = {
                                shareExportedMedia(dialogCtx, doneMedia.contentUri, doneMedia.mimeType)
                                viewModel.dismissCompletedPrompt()
                            },
                            border = BorderStroke(1.2.dp, YTColors.Cyan),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Default.Share, contentDescription = null, tint = YTColors.Cyan, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Share", color = YTColors.Cyan, fontWeight = FontWeight.Bold, fontSize = 12.5.sp)
                        }
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        OutlinedButton(
                            onClick = {
                                viewModel.setShowTerminal(true)
                                viewModel.dismissCompletedPrompt()
                            },
                            border = BorderStroke(1.dp, YTColors.GoldDark),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Default.Terminal, contentDescription = null, tint = YTColors.Gold, modifier = Modifier.size(15.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Show Logs", color = YTColors.Gold, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        }
                        OutlinedButton(
                            onClick = {
                                viewModel.setActiveTab(2)
                                viewModel.dismissCompletedPrompt()
                            },
                            border = BorderStroke(1.dp, YTColors.BorderMuted),
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Downloaded", color = YTColors.TextPrimary, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = viewModel::dismissCompletedPrompt) {
                    Text("Close", color = YTColors.TextSecondary)
                }
            },
        )
    }
}

@Composable
private fun SearchTabContent(
    query: String,
    isSearching: Boolean,
    results: List<VideoItem>,
    selectedVideo: VideoItem?,
    onQueryChange: (String) -> Unit,
    onSearch: () -> Unit,
    onSelectVideo: (VideoItem) -> Unit,
    onSaveToDownload: (VideoItem) -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = query,
                onValueChange = onQueryChange,
                placeholder = { Text("Search YouTube or paste URL...", fontSize = 13.sp) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                keyboardActions = KeyboardActions(onSearch = { onSearch() }),
                shape = RoundedCornerShape(12.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = Color(0xFF090D15),
                    unfocusedContainerColor = Color(0xFF090D15),
                    focusedBorderColor = YTColors.Gold,
                    unfocusedBorderColor = YTColors.BorderMuted,
                    focusedTextColor = YTColors.TextPrimary,
                    unfocusedTextColor = YTColors.TextPrimary,
                ),
                modifier = Modifier.weight(1f),
            )
            Button(
                onClick = onSearch,
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
            ) {
                if (isSearching) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
                } else {
                    Icon(Icons.Default.Search, contentDescription = "Search", tint = Color.White)
                }
            }
        }

        if (results.isEmpty()) {
            Surface(
                modifier = Modifier.fillMaxSize(),
                shape = RoundedCornerShape(14.dp),
                color = YTColors.BgPanel,
                border = BorderStroke(1.dp, YTColors.BorderMuted),
            ) {
                Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(24.dp)) {
                    Text(
                        text = if (isSearching) {
                            "Searching YouTube..."
                        } else {
                            "Search for any video above, or tap Share → YT Unlocked inside the YouTube app!"
                        },
                        color = YTColors.TextSecondary,
                        fontSize = 13.sp,
                    )
                }
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(results.distinctBy { it.videoId }, key = { it.videoId }) { video ->
                    val isSel = selectedVideo?.videoId == video.videoId
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = if (isSel) Color(0xFF22161B) else Color(0xFF10151F),
                        border = BorderStroke(if (isSel) 1.5.dp else 1.dp, if (isSel) YTColors.Crimson else YTColors.BorderMuted),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onSelectVideo(video) },
                    ) {
                        Row(
                            modifier = Modifier.padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            VideoThumbnail(
                                url = video.thumbnailUrl,
                                modifier = Modifier.size(width = 112.dp, height = 64.dp),
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(
                                    text = video.title,
                                    color = YTColors.TextPrimary,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(
                                        text = video.channel,
                                        color = YTColors.TextSecondary,
                                        fontSize = 11.sp,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f, fill = false),
                                    )
                                    Surface(
                                        shape = RoundedCornerShape(5.dp),
                                        color = Color(0xFF26161C),
                                        border = BorderStroke(1.dp, Color(0xFF4A2525)),
                                    ) {
                                        Text(
                                            text = video.durationText,
                                            color = YTColors.Gold,
                                            fontSize = 10.sp,
                                            fontWeight = FontWeight.Bold,
                                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                        )
                                    }
                                }
                            }
                            IconButton(onClick = { onSaveToDownload(video) }) {
                                Icon(Icons.Default.PlaylistAdd, contentDescription = "Add to To Download", tint = YTColors.Gold)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ToDownloadTabContent(
    items: List<CollectionEntry>,
    onDownloadOne: (CollectionEntry) -> Unit,
    onDownloadAll: () -> Unit,
    onRemove: (Long) -> Unit,
    onClearDone: () -> Unit,
    onOpenImport: () -> Unit,
    onOpenOptions: (CollectionEntry) -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Button(
                onClick = onDownloadAll,
                colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f),
            ) {
                Icon(Icons.Default.Download, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Download All", fontWeight = FontWeight.Bold, fontSize = 12.5.sp)
            }
            OutlinedButton(
                onClick = onOpenImport,
                border = BorderStroke(1.dp, YTColors.GoldDark),
                shape = RoundedCornerShape(12.dp),
            ) {
                Icon(Icons.Default.Add, contentDescription = null, tint = YTColors.Gold, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text("Playlist", color = YTColors.Gold, fontSize = 12.sp)
            }
            OutlinedButton(
                onClick = onClearDone,
                border = BorderStroke(1.dp, YTColors.BorderMuted),
                shape = RoundedCornerShape(12.dp),
            ) {
                Text("Clear Done", color = YTColors.TextSecondary, fontSize = 12.sp)
            }
        }

        if (items.isEmpty()) {
            Surface(
                modifier = Modifier.fillMaxSize(),
                shape = RoundedCornerShape(14.dp),
                color = YTColors.BgPanel,
                border = BorderStroke(1.dp, YTColors.BorderMuted),
            ) {
                Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(24.dp)) {
                    Text(
                        text = "Your 'To Download' collection is empty.\nShare any video from YouTube → YT Unlocked, or tap + on search results.",
                        color = YTColors.TextSecondary,
                        fontSize = 13.sp,
                    )
                }
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(items, key = { it.id }) { entry ->
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = Color(0xFF10151F),
                        border = BorderStroke(1.dp, YTColors.BorderMuted),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onOpenOptions(entry) },
                    ) {
                        Row(
                            modifier = Modifier.padding(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            VideoThumbnail(
                                url = entry.thumbnailUrl,
                                modifier = Modifier.size(width = 104.dp, height = 58.dp),
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(
                                    text = entry.title,
                                    color = YTColors.TextPrimary,
                                    fontSize = 12.5.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                val statusColor = when (entry.status) {
                                    SavedStatus.DOWNLOADED -> YTColors.Emerald
                                    SavedStatus.DOWNLOADING, SavedStatus.QUEUED -> YTColors.Cyan
                                    SavedStatus.FAILED -> YTColors.Crimson
                                    SavedStatus.SAVED -> YTColors.Gold
                                }
                                Text(
                                    text = "${entry.durationText}  •  ${entry.status.name}",
                                    color = statusColor,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                )
                            }
                            IconButton(onClick = { onDownloadOne(entry) }) {
                                Icon(Icons.Default.Download, contentDescription = "Download", tint = YTColors.Cyan)
                            }
                            IconButton(onClick = { onRemove(entry.id) }) {
                                Icon(Icons.Default.Delete, contentDescription = "Remove", tint = YTColors.TextSecondary)
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun openExportedMedia(context: Context, contentUri: String, mimeType: String) {
    val uri = Uri.parse(contentUri)
    val viewIntent = Intent(Intent.ACTION_VIEW).apply {
        setDataAndType(uri, mimeType)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    runCatching { context.startActivity(Intent.createChooser(viewIntent, "Play / Open with")) }
}

private fun shareExportedMedia(context: Context, contentUri: String, mimeType: String) {
    val uri = Uri.parse(contentUri)
    val shareIntent = Intent(Intent.ACTION_SEND).apply {
        type = mimeType
        putExtra(Intent.EXTRA_STREAM, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    runCatching { context.startActivity(Intent.createChooser(shareIntent, "Share media")) }
}

@Composable
private fun DownloadedTabContent(
    items: List<DownloadedEntry>,
    onRemove: (Long) -> Unit,
) {
    val context = LocalContext.current

    fun openMedia(entry: DownloadedEntry) = openExportedMedia(context, entry.contentUri, entry.mimeType)

    fun shareMedia(entry: DownloadedEntry) = shareExportedMedia(context, entry.contentUri, entry.mimeType)

    if (items.isEmpty()) {
        Surface(
            modifier = Modifier.fillMaxSize(),
            shape = RoundedCornerShape(14.dp),
            color = YTColors.BgPanel,
            border = BorderStroke(1.dp, YTColors.BorderMuted),
        ) {
            Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(24.dp)) {
                Text(
                    text = "No downloaded videos or audio yet.\nCompleted downloads appear here with one-tap playback.",
                    color = YTColors.TextSecondary,
                    fontSize = 13.sp,
                )
            }
        }
    } else {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            items(items, key = { it.id }) { entry ->
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = Color(0xFF10151F),
                    border = BorderStroke(1.dp, YTColors.BorderMuted),
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { openMedia(entry) },
                ) {
                    Row(
                        modifier = Modifier.padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        VideoThumbnail(
                            url = entry.thumbnailUrl,
                            modifier = Modifier.size(width = 104.dp, height = 58.dp),
                        )
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                text = entry.title,
                                color = YTColors.TextPrimary,
                                fontSize = 12.5.sp,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            val sizeLabel = formatFileSize(entry.sizeBytes)
                            val typeBadge = if (entry.isAudioOnly) "MP3 Audio" else "MP4 Video"
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                Surface(
                                    shape = RoundedCornerShape(5.dp),
                                    color = if (entry.isAudioOnly) Color(0xFF2B1F11) else Color(0xFF0E2936),
                                    border = BorderStroke(1.dp, if (entry.isAudioOnly) YTColors.GoldDark else YTColors.CyanDark),
                                ) {
                                    Text(
                                        text = typeBadge,
                                        color = if (entry.isAudioOnly) YTColors.Gold else YTColors.Cyan,
                                        fontSize = 9.5.sp,
                                        fontWeight = FontWeight.Bold,
                                        modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                    )
                                }
                                Text(
                                    text = buildString {
                                        append(entry.durationText)
                                        if (sizeLabel.isNotEmpty()) append(" • $sizeLabel")
                                    },
                                    color = YTColors.TextSecondary,
                                    fontSize = 11.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Text(
                                text = entry.displayPath,
                                color = YTColors.TextMuted,
                                fontSize = 10.sp,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        IconButton(onClick = { openMedia(entry) }) {
                            Icon(Icons.Default.PlayArrow, contentDescription = "Play", tint = YTColors.Cyan)
                        }
                        IconButton(onClick = { shareMedia(entry) }) {
                            Icon(Icons.Default.Share, contentDescription = "Share", tint = YTColors.Gold)
                        }
                        IconButton(onClick = { onRemove(entry.id) }) {
                            Icon(Icons.Default.Delete, contentDescription = "Remove", tint = YTColors.TextSecondary)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DownloadStudioSheetContent(
    video: VideoItem,
    isResolving: Boolean,
    streamMode: StreamMode,
    quality: VideoQuality,
    trimEnabled: Boolean,
    trimStartSec: Long,
    trimEndSec: Long,
    onModeChange: (StreamMode) -> Unit,
    onQualityChange: (VideoQuality) -> Unit,
    onTrimToggle: (Boolean) -> Unit,
    onTrimChange: (Long, Long) -> Unit,
    onDownloadNow: () -> Unit,
    onSaveToCollection: () -> Unit,
) {
    val maxDur = (video.durationSeconds ?: 300L).coerceAtLeast(2L).toFloat()

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            VideoThumbnail(
                url = video.thumbnailUrl,
                modifier = Modifier.size(width = 110.dp, height = 62.dp),
            )
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = video.title,
                    color = YTColors.TextPrimary,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = if (isResolving) "Resolving YouTube info..." else "${video.channel} • ${video.durationText}",
                    color = YTColors.Gold,
                    fontSize = 11.5.sp,
                )
            }
        }

        Text("Stream Type", color = YTColors.TextSecondary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            StreamMode.entries.forEach { mode ->
                BubbleChip(
                    title = mode.label,
                    subtitle = mode.subtitle,
                    selected = streamMode == mode,
                    accentStart = YTColors.Crimson,
                    accentEnd = YTColors.CrimsonDark,
                    onClick = { onModeChange(mode) },
                    modifier = Modifier.weight(1f),
                )
            }
        }

        Text(
            text = if (streamMode == StreamMode.AUDIO_ONLY) "Audio Output (192 kbps MP3 → Music)" else "Video Quality (720p – 4K)",
            color = YTColors.TextSecondary,
            fontSize = 12.sp,
            fontWeight = FontWeight.Bold,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            VideoQuality.entries.forEach { q ->
                BubbleChip(
                    title = q.label,
                    subtitle = q.subtitle,
                    selected = quality == q,
                    enabled = streamMode != StreamMode.AUDIO_ONLY,
                    accentStart = YTColors.Gold,
                    accentEnd = YTColors.GoldDark,
                    onClick = { onQualityChange(q) },
                    modifier = Modifier.weight(1f),
                )
            }
        }

        Text("Clip Range", color = YTColors.TextSecondary, fontSize = 12.sp, fontWeight = FontWeight.Bold)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            BubbleChip(
                title = "Full Video",
                selected = !trimEnabled,
                accentStart = YTColors.Cyan,
                accentEnd = YTColors.CyanDark,
                onClick = { onTrimToggle(false) },
                modifier = Modifier.weight(1f),
            )
            BubbleChip(
                title = "Trim Part",
                selected = trimEnabled,
                accentStart = YTColors.Cyan,
                accentEnd = YTColors.CyanDark,
                onClick = { onTrimToggle(true) },
                modifier = Modifier.weight(1f),
            )
        }

        if (trimEnabled) {
            val sFloat = trimStartSec.toFloat().coerceIn(0f, maxDur - 1f)
            val eFloat = trimEndSec.toFloat().coerceIn(sFloat + 1f, maxDur)
            RangeSlider(
                value = sFloat..eFloat,
                onValueChange = { range ->
                    onTrimChange(range.start.toLong(), range.endInclusive.toLong())
                },
                valueRange = 0f..maxDur,
                colors = SliderDefaults.colors(
                    thumbColor = YTColors.Gold,
                    activeTrackColor = YTColors.Crimson,
                    inactiveTrackColor = YTColors.BorderMuted,
                ),
            )
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Start: ${formatDuration(trimStartSec)}", color = YTColors.TextPrimary, fontSize = 12.sp)
                Text("Clip: ${formatDuration((trimEndSec - trimStartSec).coerceAtLeast(0L))}", color = YTColors.Cyan, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                Text("End: ${formatDuration(trimEndSec)}", color = YTColors.TextPrimary, fontSize = 12.sp)
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth().padding(bottom = 18.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            OutlinedButton(
                onClick = onSaveToCollection,
                border = BorderStroke(1.2.dp, YTColors.Gold),
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Default.BookmarkAdded, contentDescription = null, tint = YTColors.Gold, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("To Download", color = YTColors.Gold, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            }
            Button(
                onClick = onDownloadNow,
                colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Icon(Icons.Default.Download, contentDescription = null, tint = Color.White, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Download Now", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            }
        }
    }
}

@Composable
private fun TerminalOutputCard(
    lines: List<String>,
    onClear: () -> Unit,
    onHide: () -> Unit,
) {
    val listState = rememberLazyListState()
    val clipboard = LocalClipboardManager.current

    LaunchedEffect(lines.size) {
        if (lines.isNotEmpty()) {
            listState.animateScrollToItem(lines.lastIndex)
        }
    }

    Surface(
        shape = RoundedCornerShape(12.dp),
        color = Color(0xFF05080E),
        border = BorderStroke(1.dp, YTColors.CyanDark),
        modifier = Modifier.fillMaxWidth().height(170.dp),
    ) {
        Column(modifier = Modifier.fillMaxSize().padding(8.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(
                    imageVector = Icons.Default.Terminal,
                    contentDescription = null,
                    tint = YTColors.Cyan,
                    modifier = Modifier.size(15.dp),
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    text = "TERMINAL LOGS (${lines.size})",
                    color = YTColors.Cyan,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.ExtraBold,
                    letterSpacing = 0.8.sp,
                )
                Spacer(Modifier.weight(1f))
                TextButton(
                    onClick = { clipboard.setText(AnnotatedString(lines.joinToString("\n"))) },
                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp),
                    modifier = Modifier.height(26.dp),
                ) {
                    Icon(Icons.Default.ContentCopy, contentDescription = null, tint = YTColors.TextSecondary, modifier = Modifier.size(13.dp))
                    Spacer(Modifier.width(3.dp))
                    Text("Copy", color = YTColors.TextSecondary, fontSize = 10.5.sp)
                }
                TextButton(
                    onClick = onClear,
                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp),
                    modifier = Modifier.height(26.dp),
                ) {
                    Text("Clear", color = YTColors.Gold, fontSize = 10.5.sp)
                }
                IconButton(onClick = onHide, modifier = Modifier.size(26.dp)) {
                    Icon(Icons.Default.Close, contentDescription = "Hide Terminal", tint = YTColors.TextMuted, modifier = Modifier.size(15.dp))
                }
            }
            Spacer(Modifier.height(4.dp))
            if (lines.isEmpty()) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Text(
                        text = "No yt-dlp or FFmpeg output yet.",
                        color = YTColors.TextMuted,
                        fontFamily = FontFamily.Monospace,
                        fontSize = 11.sp,
                    )
                }
            } else {
                LazyColumn(
                    state = listState,
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    items(lines) { line ->
                        val lineColor = when {
                            line.contains("[ERROR]") || line.contains("ERROR:", ignoreCase = true) -> Color(0xFFFCA5A5)
                            line.contains("[update]") -> Color(0xFFFDE68A)
                            line.contains("[download]") -> Color(0xFF6EE7B7)
                            else -> Color(0xFFCBD5E1)
                        }
                        Text(
                            text = line,
                            color = lineColor,
                            fontFamily = FontFamily.Monospace,
                            fontSize = 10.5.sp,
                            lineHeight = 14.sp,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun AppOptionsSheetContent(
    showTerminal: Boolean,
    onToggleTerminal: (Boolean) -> Unit,
    updateChannel: UpdateChannelOption,
    onSelectChannel: (UpdateChannelOption) -> Unit,
    engineVersions: EngineVersions,
    isCheckingUpdates: Boolean,
    isUpdatingEngine: Boolean,
    onCheckUpdates: () -> Unit,
    onClearCache: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 6.dp)
            .padding(bottom = 22.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = "App Options & Engine Updates",
            color = YTColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.ExtraBold,
        )

        Surface(
            shape = RoundedCornerShape(12.dp),
            color = YTColors.BgSubPanel,
            border = BorderStroke(1.dp, YTColors.BorderMuted),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
            ) {
                Icon(Icons.Default.Terminal, contentDescription = null, tint = YTColors.Cyan)
                Spacer(Modifier.width(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Show Live Terminal",
                        color = YTColors.TextPrimary,
                        fontSize = 13.5.sp,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "Hidden natively by default. Enable to inspect yt-dlp & FFmpeg logs.",
                        color = YTColors.TextMuted,
                        fontSize = 11.5.sp,
                    )
                }
                Switch(
                    checked = showTerminal,
                    onCheckedChange = onToggleTerminal,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = Color.White,
                        checkedTrackColor = YTColors.CyanDark,
                        uncheckedThumbColor = YTColors.TextMuted,
                        uncheckedTrackColor = YTColors.BgRoot,
                    ),
                )
            }
        }

        Surface(
            shape = RoundedCornerShape(12.dp),
            color = YTColors.BgSubPanel,
            border = BorderStroke(1.dp, YTColors.BorderMuted),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = "Installed Native Engines",
                    color = YTColors.TextSecondary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = "yt-dlp version: ${engineVersions.ytDlpVersion}",
                    color = YTColors.TextPrimary,
                    fontSize = 12.5.sp,
                )
                if (engineVersions.latestYtDlpTag != null) {
                    Text(
                        text = if (engineVersions.ytDlpUpdateAvailable) {
                            "Latest yt-dlp (${updateChannel.label}): ${engineVersions.latestYtDlpTag} (Update Available)"
                        } else {
                            "Latest yt-dlp (${updateChannel.label}): ${engineVersions.latestYtDlpTag} (Up to Date)"
                        },
                        color = if (engineVersions.ytDlpUpdateAvailable) YTColors.Gold else YTColors.Emerald,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                Text(
                    text = "FFmpeg runtime: ${engineVersions.ffmpegVersion}",
                    color = YTColors.TextPrimary,
                    fontSize = 12.5.sp,
                )
                if (engineVersions.latestFfmpegBundleTag != null) {
                    Text(
                        text = if (engineVersions.ffmpegBundleUpdateAvailable) {
                            "FFmpeg module 0.18.1 bundled (upstream ${engineVersions.latestFfmpegBundleTag} requires APK update)."
                        } else {
                            "FFmpeg module 0.18.1 matches latest ${engineVersions.latestFfmpegBundleTag}."
                        },
                        color = YTColors.TextMuted,
                        fontSize = 11.sp,
                    )
                }
                Text(
                    text = engineVersions.statusNote + (engineVersions.lastCheckedAt?.let { " • Checked $it" } ?: ""),
                    color = YTColors.TextMuted,
                    fontSize = 11.sp,
                )
            }
        }

        Text(
            text = "yt-dlp Update Channel",
            color = YTColors.TextSecondary,
            fontSize = 12.sp,
            fontWeight = FontWeight.Bold,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            UpdateChannelOption.entries.forEach { channel ->
                BubbleChip(
                    title = channel.label,
                    subtitle = if (channel == UpdateChannelOption.STABLE) "Recommended" else "Latest fixes",
                    selected = updateChannel == channel,
                    accentStart = YTColors.Gold,
                    accentEnd = YTColors.GoldDark,
                    onClick = { onSelectChannel(channel) },
                    modifier = Modifier.weight(1f),
                )
            }
        }

        Button(
            onClick = onCheckUpdates,
            enabled = !isCheckingUpdates && !isUpdatingEngine,
            colors = ButtonDefaults.buttonColors(containerColor = YTColors.Crimson),
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) {
            if (isCheckingUpdates || isUpdatingEngine) {
                CircularProgressIndicator(
                    modifier = Modifier.size(18.dp),
                    color = Color.White,
                    strokeWidth = 2.dp,
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = if (isUpdatingEngine) "Updating yt-dlp..." else "Checking Versions...",
                    color = Color.White,
                    fontWeight = FontWeight.Bold,
                )
            } else {
                Icon(Icons.Default.Update, contentDescription = null, tint = Color.White, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text(
                    text = "Check yt-dlp & FFmpeg Updates",
                    color = Color.White,
                    fontWeight = FontWeight.Bold,
                )
            }
        }

        OutlinedButton(
            onClick = onClearCache,
            border = BorderStroke(1.dp, YTColors.GoldDark),
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier.fillMaxWidth().height(42.dp),
        ) {
            Icon(Icons.Default.Delete, contentDescription = null, tint = YTColors.Gold, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(6.dp))
            Text(
                text = "Clear App Cache & Temp Staging",
                color = YTColors.Gold,
                fontWeight = FontWeight.Bold,
                fontSize = 12.5.sp,
            )
        }

        val sheetContext = LocalContext.current
        Surface(
            shape = RoundedCornerShape(12.dp),
            color = YTColors.BgSubPanel,
            border = BorderStroke(1.dp, YTColors.BorderMuted),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(
                        imageVector = Icons.Default.BugReport,
                        contentDescription = null,
                        tint = YTColors.Gold,
                        modifier = Modifier.size(16.dp),
                    )
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = "Solo Project Notice & GitHub",
                        color = YTColors.TextPrimary,
                        fontSize = 12.5.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
                Text(
                    text = "YT Unlocked is an independent solo project and is in active beta development, so occasional bugs may occur. Please report any bugs on GitHub.",
                    color = YTColors.TextSecondary,
                    fontSize = 11.5.sp,
                    lineHeight = 16.sp,
                )
                Text(
                    text = GITHUB_REPO_URL,
                    color = YTColors.TextMuted,
                    fontSize = 10.5.sp,
                )
                OutlinedButton(
                    onClick = { openExternalUrl(sheetContext, GITHUB_REPO_URL) },
                    border = BorderStroke(1.2.dp, YTColors.Cyan),
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth().height(42.dp),
                ) {
                    Icon(Icons.Default.BugReport, contentDescription = null, tint = YTColors.Cyan, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(
                        text = "Go to GitHub Page",
                        color = YTColors.Cyan,
                        fontWeight = FontWeight.Bold,
                        fontSize = 12.5.sp,
                    )
                }
            }
        }
    }
}

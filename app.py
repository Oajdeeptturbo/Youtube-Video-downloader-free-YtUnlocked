"""Modern digital desktop GUI for searching, trimming, and downloading YouTube videos."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
from typing import Optional

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
)
import requests

from downloader import (
    DownloadCancelled,
    DownloadProgress,
    GITHUB_REPO_URL,
    VideoResult,
    _bundled_bin_dirs,
    check_engine_updates,
    clear_log_history,
    default_dir_for_stream_mode,
    download_video,
    find_ffmpeg_location,
    format_duration,
    get_installed_engine_versions,
    get_log_history,
    install_ffmpeg_update,
    install_ytdlp_update,
    open_in_file_manager,
    parse_timestamp,
    search_youtube,
    set_log_callback,
    warmup_backend,
)
from ui_widgets import (
    BubbleChipGroup,
    DigitalProgressBar,
    TrimRangeSlider,
    VideoResultCard,
)


APP_TITLE = "YT Unlocked — Native 4K Video Downloader"

GLOBAL_QSS = """
QMainWindow, QWidget#RootCanvas {
    background-color: #090C12;
    color: #E2E8F0;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
}
QFrame#Panel {
    background-color: #111622;
    border: 1px solid #252E40;
    border-radius: 16px;
}
QFrame#SubPanel {
    background-color: #0D121C;
    border: 1px solid #2A3346;
    border-radius: 12px;
}
QLineEdit {
    background-color: #090D15;
    color: #F8FAFC;
    border: 1.3px solid #2B3447;
    border-radius: 11px;
    padding: 8px 12px;
    font-size: 13px;
    selection-background-color: #EF4444;
}
QLineEdit:focus {
    border: 1.5px solid #F59E0B;
}
QLineEdit:disabled {
    background-color: #0C1018;
    color: #475569;
    border: 1px solid #1C2331;
}
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #EF4444, stop:1 #B91C1C);
    color: #FFFFFF;
    border: 1px solid #FCA5A5;
    border-radius: 12px;
    padding: 10px 18px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #F87171, stop:1 #DC2626);
    border: 1px solid #FDE68A;
}
QPushButton#PrimaryBtn:disabled {
    background: #1C222E;
    color: #64748B;
    border: 1px solid #293242;
}
QPushButton#SecondaryBtn {
    background-color: #161D2B;
    color: #CBD5E1;
    border: 1px solid #2C364A;
    border-radius: 10px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton#SecondaryBtn:hover {
    background-color: #1F283B;
    border-color: #F59E0B;
    color: #FFFFFF;
}
QPushButton#DangerBtn {
    background-color: #36151C;
    color: #FDA4AF;
    border: 1px solid #7F1D1D;
    border-radius: 12px;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#DangerBtn:hover {
    background-color: #531D28;
    color: #FFFFFF;
}
QPushButton#DangerBtn:disabled {
    background-color: #141923;
    color: #475569;
    border: 1px solid #202837;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: #0B0F17;
    width: 8px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #2C364A;
    min-height: 28px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #EF4444;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QFrame#TitleBar {
    background-color: #0E131D;
    border: 1px solid #252E40;
    border-radius: 14px;
}
QPushButton#WinBtn {
    background-color: #161D2B;
    color: #CBD5E1;
    border: 1px solid #2B3548;
    border-radius: 9px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#WinBtn:hover {
    background-color: #212B3F;
    border-color: #F59E0B;
    color: #FFFFFF;
}
QPushButton#WinCloseBtn {
    background-color: #161D2B;
    color: #CBD5E1;
    border: 1px solid #2B3548;
    border-radius: 9px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#WinCloseBtn:hover {
    background-color: #DC2626;
    border-color: #FCA5A5;
    color: #FFFFFF;
}
"""


def _find_icon_path() -> Optional[Path]:
    for folder in _bundled_bin_dirs():
        candidate = folder / "app.ico"
        if candidate.is_file():
            return candidate
    return None


class WorkerSignals(QObject):
    """Thread-safe Qt signals emitted from background search/download threads."""

    search_done = Signal(int, list)
    search_error = Signal(int, str)
    thumb_ready = Signal(int, str, object)
    thumb_failed = Signal(int, str)
    download_progress = Signal(object)
    download_done = Signal(str, str, str)
    download_cancelled = Signal(str)
    download_error = Signal(str)
    terminal_line = Signal(str)
    update_check_done = Signal(dict, bool)
    update_install_done = Signal(bool, str)


class EngineOptionsDialog(QDialog):
    """App Options modal: hidden terminal toggle, engine updater, and solo-project GitHub card."""

    def __init__(self, parent_window: "YouTubeStudioWindow") -> None:
        super().__init__(parent_window)
        self._win = parent_window
        self.setWindowTitle("App Options & Engine Updates")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setStyleSheet(
            "QDialog { background-color: #0D121C; color: #E2E8F0; }"
            "QLabel { background: transparent; }"
            "QCheckBox { color: #F8FAFC; font-size: 13px; font-weight: 700; spacing: 8px; }"
            "QComboBox { background-color: #090D15; color: #F8FAFC; border: 1px solid #2B3447; "
            "border-radius: 9px; padding: 6px 10px; font-size: 12.5px; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        hdr = QLabel("App Options & Native Engine")
        hdr.setStyleSheet("color: #F8FAFC; font-size: 16px; font-weight: 800;")
        root.addWidget(hdr)

        # Terminal Toggle Card
        term_card = QFrame()
        term_card.setObjectName("SubPanel")
        term_lay = QVBoxLayout(term_card)
        term_lay.setContentsMargins(12, 10, 12, 10)
        term_lay.setSpacing(4)

        self._term_check = QCheckBox("Show Live Terminal Output")
        self._term_check.setChecked(self._win.is_terminal_visible())
        self._term_check.toggled.connect(self._win.set_terminal_visible)
        term_lay.addWidget(self._term_check)

        term_hint = QLabel(
            "Hidden natively by default. Enable to inspect live yt-dlp, FFmpeg, search, and updater logs inside the app."
        )
        term_hint.setWordWrap(True)
        term_hint.setStyleSheet("color: #94A3B8; font-size: 11.5px;")
        term_lay.addWidget(term_hint)
        root.addWidget(term_card)

        # Engine Versions & Updates Card
        eng_card = QFrame()
        eng_card.setObjectName("SubPanel")
        eng_lay = QVBoxLayout(eng_card)
        eng_lay.setContentsMargins(12, 10, 12, 10)
        eng_lay.setSpacing(8)

        eng_title = QLabel("Installed Engines (yt-dlp & FFmpeg)")
        eng_title.setStyleSheet("color: #CBD5E1; font-size: 12.5px; font-weight: 700;")
        eng_lay.addWidget(eng_title)

        self._versions_lbl = QLabel("")
        self._versions_lbl.setWordWrap(True)
        self._versions_lbl.setStyleSheet("color: #E2E8F0; font-size: 12px; line-height: 1.4;")
        eng_lay.addWidget(self._versions_lbl)

        chan_row = QHBoxLayout()
        chan_lbl = QLabel("yt-dlp Channel:")
        chan_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        chan_row.addWidget(chan_lbl)
        self._channel_combo = QComboBox()
        self._channel_combo.addItem("Stable (Recommended)", "stable")
        self._channel_combo.addItem("Nightly (Latest Fixes)", "nightly")
        idx = 1 if self._win.get_update_channel() == "nightly" else 0
        self._channel_combo.setCurrentIndex(idx)
        self._channel_combo.currentIndexChanged.connect(
            lambda i: self._win.set_update_channel(str(self._channel_combo.itemData(i)))
        )
        chan_row.addWidget(self._channel_combo, stretch=1)
        eng_lay.addLayout(chan_row)

        self._check_btn = QPushButton("Check yt-dlp & FFmpeg Updates")
        self._check_btn.setObjectName("PrimaryBtn")
        self._check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._check_btn.clicked.connect(lambda: self._win.trigger_update_check(auto_triggered=False))
        eng_lay.addWidget(self._check_btn)
        root.addWidget(eng_card)

        # Solo Project Notice & GitHub Card
        gh_card = QFrame()
        gh_card.setObjectName("SubPanel")
        gh_lay = QVBoxLayout(gh_card)
        gh_lay.setContentsMargins(12, 10, 12, 10)
        gh_lay.setSpacing(6)

        gh_title = QLabel("Solo Project Notice & Bug Reports")
        gh_title.setStyleSheet("color: #FCD34D; font-size: 12.5px; font-weight: 700;")
        gh_lay.addWidget(gh_title)

        gh_desc = QLabel(
            "YT Unlocked is developed as an independent solo project and may occasionally have bugs. "
            "If you hit an issue or extraction error, please report it on our GitHub page."
        )
        gh_desc.setWordWrap(True)
        gh_desc.setStyleSheet("color: #CBD5E1; font-size: 11.5px;")
        gh_lay.addWidget(gh_desc)

        gh_url = QLabel(GITHUB_REPO_URL)
        gh_url.setStyleSheet("color: #64748B; font-size: 11px;")
        gh_lay.addWidget(gh_url)

        gh_btn = QPushButton("Go to GitHub Page ↗")
        gh_btn.setObjectName("SecondaryBtn")
        gh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        gh_btn.setStyleSheet(
            "background-color: #102030; color: #22D3EE; border: 1px solid #0284C7; "
            "border-radius: 10px; padding: 8px 14px; font-weight: 700;"
        )
        gh_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
        gh_lay.addWidget(gh_btn)
        root.addWidget(gh_card)

        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("Done")
        close_btn.setObjectName("SecondaryBtn")
        close_btn.setMinimumWidth(90)
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        root.addLayout(close_row)

        self.refresh_state()

    def refresh_state(self) -> None:
        info = self._win.get_update_status_snapshot()
        lines = [
            f"yt-dlp: {info.get('ytdlp_version', '?')} ({info.get('ytdlp_source', 'Bundled')})",
            f"FFmpeg: {info.get('ffmpeg_version', '?')} ({info.get('ffmpeg_source', 'Bundled')})",
        ]
        if info.get("ytdlp_latest"):
            lines.append(f"Latest yt-dlp ({info.get('channel', 'stable')}): {info['ytdlp_latest']}")
        if info.get("ffmpeg_latest"):
            lines.append(f"Latest FFmpeg release: {info['ffmpeg_latest']}")
        if info.get("status_note"):
            lines.append(str(info["status_note"]))
        self._versions_lbl.setText("\n".join(lines))
        busy = self._win.is_update_busy()
        self._check_btn.setEnabled(not busy)
        self._check_btn.setText("Checking / Updating..." if busy else "Check yt-dlp & FFmpeg Updates")


class CustomTitleBar(QFrame):
    """Integrated dark digital title bar replacing the default OS chrome."""

    def __init__(self, parent_window: "YouTubeStudioWindow") -> None:
        super().__init__(parent_window)
        self._win = parent_window
        self._drag_pos: Optional[QPoint] = None
        self.setObjectName("TitleBar")
        self.setFixedHeight(48)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 10, 6)
        row.setSpacing(8)

        icon_path = _find_icon_path()
        if icon_path:
            icon_lbl = QLabel()
            icon_lbl.setFixedSize(26, 26)
            icon_lbl.setPixmap(QIcon(str(icon_path)).pixmap(26, 26))
            icon_lbl.setStyleSheet("background: transparent;")
            row.addWidget(icon_lbl)

        yt_lbl = QLabel("YT")
        yt_lbl.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #EF4444, stop:1 #B91C1C);"
            "color: #FFFFFF; font-size: 11.5px; font-weight: 800; padding: 4px 8px; border-radius: 7px;"
        )
        row.addWidget(yt_lbl)

        unlocked_lbl = QLabel("UNLOCKED")
        unlocked_lbl.setStyleSheet(
            "color: #FBBF24; font-size: 13px; font-weight: 800; letter-spacing: 1px; background: transparent;"
        )
        row.addWidget(unlocked_lbl)

        title_lbl = QLabel("•  Native 4K Search, Trim & Downloader")
        title_lbl.setStyleSheet("color: #94A3B8; font-size: 12.5px; font-weight: 600; background: transparent;")
        row.addWidget(title_lbl)
        row.addStretch()

        self.ffmpeg_badge = QLabel("")
        row.addWidget(self.ffmpeg_badge)

        self.options_btn = QPushButton("Options")
        self.options_btn.setObjectName("WinBtn")
        self.options_btn.setFixedHeight(30)
        self.options_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.options_btn.setToolTip("Open App Options, Terminal Logs & Engine Updates")
        self.options_btn.setStyleSheet(
            "background-color: #161D2B; color: #F8FAFC; border: 1px solid #2B3548; "
            "border-radius: 9px; padding: 0 10px; font-size: 11.5px; font-weight: 700;"
        )
        row.addWidget(self.options_btn)

        min_btn = QPushButton("—")
        min_btn.setObjectName("WinBtn")
        min_btn.setFixedSize(34, 30)
        min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        min_btn.setToolTip("Minimize")
        min_btn.clicked.connect(self._win.showMinimized)
        row.addWidget(min_btn)

        self.max_btn = QPushButton("❐")
        self.max_btn.setObjectName("WinBtn")
        self.max_btn.setFixedSize(34, 30)
        self.max_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.max_btn.setToolTip("Restore / Maximize")
        self.max_btn.clicked.connect(self._win.toggle_maximize)
        row.addWidget(self.max_btn)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("WinCloseBtn")
        close_btn.setFixedSize(34, 30)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Close")
        close_btn.clicked.connect(self._win.close)
        row.addWidget(close_btn)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._win.toggle_maximize()
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self._win.is_custom_maximized():
                ratio_x = event.position().x() / max(1, self.width())
                self._win.apply_maximized(False)
                restored_w = self._win.width()
                new_x = int(event.globalPosition().x() - restored_w * ratio_x)
                new_y = int(event.globalPosition().y() - 20)
                self._win.move(new_x, max(0, new_y))

            handle = self._win.windowHandle()
            if handle is not None and handle.startSystemMove():
                return
            self._drag_pos = event.globalPosition().toPoint() - self._win.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._win.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)


class YouTubeStudioWindow(QMainWindow):
    """Main desktop studio window for searching, trimming, and downloading videos."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        icon_path = _find_icon_path()
        if icon_path:
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self._restore_geom = QRect(120, 80, 1200, 840)
        self._is_maximized = False
        self._initial_max_done = False
        self.setGeometry(self._restore_geom)
        self.setMinimumSize(960, 680)

        self._signals = WorkerSignals()
        self._connect_signals()

        self._search_generation = 0
        self._is_searching = False
        self._is_downloading = False
        self._cancel_requested = threading.Event()
        self._syncing_trim = False

        self._cards: list[VideoResultCard] = []
        self._thumb_targets: dict[str, VideoResultCard] = {}
        self._thumb_cache: dict[str, QPixmap] = {}
        self._thumb_session = requests.Session()
        self._thumb_pool = ThreadPoolExecutor(max_workers=6)
        self._selected_video: Optional[VideoResult] = None
        self._auto_output_dir = True
        self._output_dir = str(default_dir_for_stream_mode("Video + Audio"))

        self._show_terminal = False
        self._update_channel = "stable"
        self._is_checking_updates = False
        self._is_updating_engine = False
        self._update_status_snapshot: dict = {"status_note": "Auto-check pending..."}
        self._options_dialog: Optional[EngineOptionsDialog] = None

        set_log_callback(self._signals.terminal_line.emit)

        self._build_ui()
        self._refresh_ffmpeg_badge()
        QTimer.singleShot(0, self._search_input.setFocus)
        QTimer.singleShot(
            120,
            lambda: threading.Thread(target=self._warmup_all, daemon=True).start(),
        )
        QTimer.singleShot(900, lambda: self.trigger_update_check(auto_triggered=True))

    def _warmup_all(self) -> None:
        warmup_backend()
        try:
            self._thumb_session.get("https://i.ytimg.com/generate_204", timeout=4)
        except Exception:  # noqa: BLE001
            pass

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._initial_max_done:
            self._initial_max_done = True
            QTimer.singleShot(0, lambda: self.apply_maximized(True))

    def _connect_signals(self) -> None:
        self._signals.search_done.connect(self._on_search_done)
        self._signals.search_error.connect(self._on_search_error)
        self._signals.thumb_ready.connect(self._on_thumb_ready)
        self._signals.thumb_failed.connect(self._on_thumb_failed)
        self._signals.download_progress.connect(self._on_download_progress)
        self._signals.download_done.connect(self._on_download_done)
        self._signals.download_cancelled.connect(self._on_download_cancelled)
        self._signals.download_error.connect(self._on_download_error)
        self._signals.terminal_line.connect(self._append_terminal_line)
        self._signals.update_check_done.connect(self._on_update_check_done)
        self._signals.update_install_done.connect(self._on_update_install_done)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootCanvas")
        self.setCentralWidget(root)

        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(10)

        # --- Synced Custom Upper Bar ---
        self._title_bar = CustomTitleBar(self)
        self._ffmpeg_badge = self._title_bar.ffmpeg_badge
        self._title_bar.options_btn.clicked.connect(self._open_options_dialog)
        main_layout.addWidget(self._title_bar)

        # --- Solo-Project Beta, GitHub & Antivirus Notice Banner ---
        self._beta_banner = QFrame()
        self._beta_banner.setStyleSheet(
            "background-color: #191318; border: 1px solid #5B2B2B; border-radius: 12px;"
        )
        beta_row = QHBoxLayout(self._beta_banner)
        beta_row.setContentsMargins(12, 7, 10, 7)
        beta_row.setSpacing(10)

        beta_tag = QLabel("SOLO BETA")
        beta_tag.setStyleSheet(
            "background-color: #452B0B; color: #FCD34D; border: 1px solid #D97706; "
            "border-radius: 6px; padding: 2px 8px; font-size: 10.5px; font-weight: 800;"
        )
        beta_row.addWidget(beta_tag)

        beta_text = QLabel(
            "This is a solo project currently in beta, so occasional bugs may occur. "
            "Please report any bugs on our GitHub page, and check your antivirus if anything is blocked."
        )
        beta_text.setWordWrap(True)
        beta_text.setStyleSheet("color: #E2E8F0; font-size: 12px; background: transparent; border: none;")
        beta_row.addWidget(beta_text, stretch=1)

        beta_gh_btn = QPushButton("Go to GitHub ↗")
        beta_gh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        beta_gh_btn.setStyleSheet(
            "background-color: #102030; color: #22D3EE; border: 1px solid #0284C7; "
            "border-radius: 8px; padding: 4px 10px; font-size: 11.5px; font-weight: 700;"
        )
        beta_gh_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
        beta_row.addWidget(beta_gh_btn)

        beta_close = QPushButton("✕")
        beta_close.setFixedSize(24, 24)
        beta_close.setCursor(Qt.CursorShape.PointingHandCursor)
        beta_close.setToolTip("Dismiss notice")
        beta_close.setStyleSheet(
            "background-color: transparent; color: #94A3B8; border: none; border-radius: 6px; font-weight: 700;"
        )
        beta_close.clicked.connect(self._beta_banner.hide)
        beta_row.addWidget(beta_close)
        main_layout.addWidget(self._beta_banner)

        # --- Search Bar Panel ---
        top_panel = QFrame()
        top_panel.setObjectName("Panel")
        top_layout = QVBoxLayout(top_panel)
        top_layout.setContentsMargins(14, 12, 14, 12)
        top_layout.setSpacing(8)

        search_row = QHBoxLayout()
        search_row.setSpacing(10)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search any YouTube video by name or paste a URL...")
        self._search_input.setMinimumHeight(42)
        self._search_input.returnPressed.connect(self._start_search)
        search_row.addWidget(self._search_input, stretch=1)

        self._search_btn = QPushButton("Search")
        self._search_btn.setObjectName("PrimaryBtn")
        self._search_btn.setMinimumSize(130, 42)
        self._search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._search_btn.clicked.connect(self._start_search)
        search_row.addWidget(self._search_btn)

        top_layout.addLayout(search_row)
        main_layout.addWidget(top_panel)

        # --- Main Workspace: Left Search Results | Right Studio Controls ---
        workspace = QHBoxLayout()
        workspace.setSpacing(14)

        # Left Pane: Results
        results_panel = QFrame()
        results_panel.setObjectName("Panel")
        results_col = QVBoxLayout(results_panel)
        results_col.setContentsMargins(14, 14, 10, 14)
        results_col.setSpacing(10)

        results_header = QHBoxLayout()
        res_title = QLabel("SEARCH RESULTS")
        res_title.setStyleSheet("color: #94A3B8; font-size: 11.5px; font-weight: 700; letter-spacing: 1px;")
        results_header.addWidget(res_title)
        results_header.addStretch()
        self._results_count_lbl = QLabel("0 videos")
        self._results_count_lbl.setStyleSheet("color: #64748B; font-size: 12px;")
        results_header.addWidget(self._results_count_lbl)
        results_col.addLayout(results_header)

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.verticalScrollBar().setSingleStep(28)

        self._results_container = QWidget()
        self._results_container.setStyleSheet("background: transparent;")
        self._results_layout = QVBoxLayout(self._results_container)
        self._results_layout.setContentsMargins(2, 2, 6, 2)
        self._results_layout.setSpacing(8)

        self._empty_state_lbl = QLabel(
            "Search for a video above to see results here.\nClick any video card to configure quality, audio, and trim."
        )
        self._empty_state_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_state_lbl.setStyleSheet("color: #64748B; font-size: 13.5px; padding: 60px 20px;")
        self._results_layout.addWidget(self._empty_state_lbl)
        self._results_layout.addStretch()

        self._scroll_area.setWidget(self._results_container)
        results_col.addWidget(self._scroll_area, stretch=1)
        workspace.addWidget(results_panel, stretch=13)

        # Right Pane: Studio Controls
        studio_panel = QFrame()
        studio_panel.setObjectName("Panel")
        studio_outer = QVBoxLayout(studio_panel)
        studio_outer.setContentsMargins(16, 14, 16, 14)
        studio_outer.setSpacing(10)

        studio_hdr = QLabel("DOWNLOAD STUDIO")
        studio_hdr.setStyleSheet("color: #94A3B8; font-size: 11.5px; font-weight: 700; letter-spacing: 1px;")
        studio_outer.addWidget(studio_hdr)

        studio_scroll = QScrollArea()
        studio_scroll.setWidgetResizable(True)
        studio_scroll_body = QWidget()
        studio_scroll_body.setStyleSheet("background: transparent;")
        studio_col = QVBoxLayout(studio_scroll_body)
        studio_col.setContentsMargins(0, 2, 6, 4)
        studio_col.setSpacing(10)

        # Selected Video Summary
        selected_box = QFrame()
        selected_box.setObjectName("SubPanel")
        selected_lay = QVBoxLayout(selected_box)
        selected_lay.setContentsMargins(12, 10, 12, 10)
        selected_lay.setSpacing(4)

        self._selected_title_lbl = QLabel("No video selected")
        self._selected_title_lbl.setWordWrap(True)
        self._selected_title_lbl.setStyleSheet("color: #F8FAFC; font-size: 13.5px; font-weight: 700;")
        selected_lay.addWidget(self._selected_title_lbl)

        self._selected_meta_lbl = QLabel("Pick a video from search results on the left.")
        self._selected_meta_lbl.setStyleSheet("color: #FBBF24; font-size: 12px;")
        selected_lay.addWidget(self._selected_meta_lbl)
        studio_col.addWidget(selected_box)

        # Stream Mode Bubble Chips
        mode_lbl = QLabel("Stream Type")
        mode_lbl.setStyleSheet("color: #CBD5E1; font-size: 12.5px; font-weight: 600;")
        studio_col.addWidget(mode_lbl)

        self._mode_group = BubbleChipGroup(
            options=[
                ("Video + Audio", "MP4 -> Videos"),
                ("Video Only", "Mute -> Videos"),
                ("Audio Only", "MP3 -> Music"),
            ],
            default_key="Video + Audio",
            accent_start="#EF4444",
            accent_end="#B91C1C",
        )
        self._mode_group.selectionChanged.connect(self._on_stream_mode_changed)
        studio_col.addWidget(self._mode_group)

        # Quality Bubble Chips (720p to 4K)
        self._qual_lbl = QLabel("Video Quality (720p – 4K)")
        self._qual_lbl.setStyleSheet("color: #CBD5E1; font-size: 12.5px; font-weight: 600;")
        studio_col.addWidget(self._qual_lbl)

        self._quality_group = BubbleChipGroup(
            options=[
                ("720p", "HD"),
                ("1080p", "Full HD"),
                ("2K (1440p)", "QHD"),
                ("4K (2160p)", "Ultra HD"),
            ],
            default_key="1080p",
            accent_start="#F59E0B",
            accent_end="#B45309",
        )
        studio_col.addWidget(self._quality_group)

        # Trim Toggle + Timeline Box
        trim_lbl = QLabel("Clip Range")
        trim_lbl.setStyleSheet("color: #CBD5E1; font-size: 12.5px; font-weight: 600;")
        studio_col.addWidget(trim_lbl)

        self._trim_mode_group = BubbleChipGroup(
            options=[
                ("Full Video", "Complete length"),
                ("Trim Part", "Cut start to end"),
            ],
            default_key="Full Video",
            accent_start="#06B6D4",
            accent_end="#0284C7",
        )
        self._trim_mode_group.selectionChanged.connect(self._on_trim_mode_changed)
        studio_col.addWidget(self._trim_mode_group)

        trim_box = QFrame()
        trim_box.setObjectName("SubPanel")
        trim_box.setMinimumHeight(132)
        trim_lay = QVBoxLayout(trim_box)
        trim_lay.setContentsMargins(12, 10, 12, 12)
        trim_lay.setSpacing(8)

        self._trim_slider = TrimRangeSlider()
        self._trim_slider.setFixedHeight(44)
        self._trim_slider.rangeChanged.connect(self._on_slider_range_changed)
        trim_lay.addWidget(self._trim_slider)

        inputs_row = QHBoxLayout()
        inputs_row.setSpacing(8)

        start_col = QVBoxLayout()
        start_col.setSpacing(4)
        s_lbl = QLabel("Start")
        s_lbl.setFixedHeight(16)
        s_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self._start_input = QLineEdit("00:00")
        self._start_input.setFixedHeight(36)
        self._start_input.editingFinished.connect(self._on_text_range_edited)
        start_col.addWidget(s_lbl)
        start_col.addWidget(self._start_input)

        end_col = QVBoxLayout()
        end_col.setSpacing(4)
        e_lbl = QLabel("End")
        e_lbl.setFixedHeight(16)
        e_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self._end_input = QLineEdit("01:00")
        self._end_input.setFixedHeight(36)
        self._end_input.editingFinished.connect(self._on_text_range_edited)
        end_col.addWidget(e_lbl)
        end_col.addWidget(self._end_input)

        clip_col = QVBoxLayout()
        clip_col.setSpacing(4)
        c_lbl = QLabel("Clip Length")
        c_lbl.setFixedHeight(16)
        c_lbl.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self._clip_len_lbl = QLabel("Full")
        self._clip_len_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._clip_len_lbl.setFixedHeight(36)
        self._clip_len_lbl.setStyleSheet(
            "background-color: #090E1A; color: #22D3EE; border: 1px solid #233152; "
            "border-radius: 10px; font-weight: 700; font-size: 12px; padding: 0 10px;"
        )
        clip_col.addWidget(c_lbl)
        clip_col.addWidget(self._clip_len_lbl)

        inputs_row.addLayout(start_col, stretch=1)
        inputs_row.addLayout(end_col, stretch=1)
        inputs_row.addLayout(clip_col, stretch=1)
        trim_lay.addLayout(inputs_row)
        studio_col.addWidget(trim_box)

        # Save Directory
        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self._dir_input = QLineEdit(self._output_dir)
        self._dir_input.setFixedHeight(36)
        self._dir_input.setReadOnly(True)
        dir_row.addWidget(self._dir_input, stretch=1)

        self._auto_dir_btn = QPushButton("Auto")
        self._auto_dir_btn.setFixedHeight(36)
        self._auto_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_dir_btn.setToolTip("Automatically save videos to Videos folder and Audio Only to Music folder")
        self._auto_dir_btn.clicked.connect(self._enable_auto_directory)
        dir_row.addWidget(self._auto_dir_btn)

        browse_btn = QPushButton("Folder")
        browse_btn.setObjectName("SecondaryBtn")
        browse_btn.setFixedHeight(36)
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._choose_directory)
        dir_row.addWidget(browse_btn)

        open_btn = QPushButton("Open")
        open_btn.setObjectName("SecondaryBtn")
        open_btn.setFixedHeight(36)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self._open_output_directory)
        dir_row.addWidget(open_btn)
        studio_col.addLayout(dir_row)
        studio_col.addStretch()

        studio_scroll.setWidget(studio_scroll_body)
        studio_outer.addWidget(studio_scroll, stretch=1)

        # Action + Progress Footer (pinned at bottom)
        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        self._download_btn = QPushButton("Download Selected Video")
        self._download_btn.setObjectName("PrimaryBtn")
        self._download_btn.setMinimumHeight(46)
        self._download_btn.setEnabled(False)
        self._download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._download_btn.clicked.connect(self._start_download)
        action_row.addWidget(self._download_btn, stretch=1)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("DangerBtn")
        self._cancel_btn.setMinimumHeight(46)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._cancel_download)
        action_row.addWidget(self._cancel_btn)
        studio_outer.addLayout(action_row)

        self._progress_bar = DigitalProgressBar()
        studio_outer.addWidget(self._progress_bar)

        status_row = QHBoxLayout()
        self._status_lbl = QLabel("Ready.")
        self._status_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        self._metrics_lbl = QLabel("")
        self._metrics_lbl.setStyleSheet("color: #38BDF8; font-size: 12px; font-weight: 600;")
        status_row.addWidget(self._status_lbl, stretch=1)
        status_row.addWidget(self._metrics_lbl)
        studio_outer.addLayout(status_row)

        workspace.addWidget(studio_panel, stretch=10)
        main_layout.addLayout(workspace, stretch=1)

        # Hidden-by-default Terminal Log Panel (toggled from Options)
        self._terminal_panel = QFrame()
        self._terminal_panel.setStyleSheet(
            "background-color: #05080E; border: 1px solid #0284C7; border-radius: 12px;"
        )
        self._terminal_panel.setFixedHeight(175)
        self._terminal_panel.setVisible(False)
        term_lay = QVBoxLayout(self._terminal_panel)
        term_lay.setContentsMargins(10, 8, 10, 8)
        term_lay.setSpacing(6)

        term_hdr = QHBoxLayout()
        term_title = QLabel("LIVE TERMINAL OUTPUT (yt-dlp & FFmpeg)")
        term_title.setStyleSheet("color: #22D3EE; font-size: 11px; font-weight: 800; letter-spacing: 0.8px; border: none;")
        term_hdr.addWidget(term_title)
        term_hdr.addStretch()

        copy_log_btn = QPushButton("Copy Logs")
        copy_log_btn.setObjectName("SecondaryBtn")
        copy_log_btn.setFixedHeight(26)
        copy_log_btn.clicked.connect(
            lambda: QApplication.clipboard().setText(self._terminal_view.toPlainText())
        )
        term_hdr.addWidget(copy_log_btn)

        clear_log_btn = QPushButton("Clear")
        clear_log_btn.setObjectName("SecondaryBtn")
        clear_log_btn.setFixedHeight(26)
        clear_log_btn.clicked.connect(self._clear_terminal_logs)
        term_hdr.addWidget(clear_log_btn)

        hide_log_btn = QPushButton("Hide")
        hide_log_btn.setObjectName("SecondaryBtn")
        hide_log_btn.setFixedHeight(26)
        hide_log_btn.clicked.connect(lambda: self.set_terminal_visible(False))
        term_hdr.addWidget(hide_log_btn)
        term_lay.addLayout(term_hdr)

        self._terminal_view = QPlainTextEdit()
        self._terminal_view.setReadOnly(True)
        self._terminal_view.setFont(QFont("Consolas", 9))
        self._terminal_view.setStyleSheet(
            "background-color: #04060B; color: #CBD5E1; border: none; padding: 2px;"
        )
        for existing_line in get_log_history():
            self._terminal_view.appendPlainText(existing_line)
        term_lay.addWidget(self._terminal_view, stretch=1)
        main_layout.addWidget(self._terminal_panel)

        # Footer copyright watermark + GitHub link + bottom-right resize grip.
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(6, 0, 2, 0)
        watermark_lbl = QLabel("© SingedBeet || Oajdept Turbo")
        watermark_lbl.setStyleSheet(
            "color: #64748B; font-size: 11.5px; font-weight: 600; letter-spacing: 0.6px; background: transparent;"
        )
        grip_row.addWidget(watermark_lbl)
        grip_row.addStretch()

        footer_gh_btn = QPushButton("Go to GitHub Page ↗")
        footer_gh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        footer_gh_btn.setStyleSheet(
            "background: transparent; color: #22D3EE; border: none; font-size: 11.5px; font-weight: 700; padding: 0 8px;"
        )
        footer_gh_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
        grip_row.addWidget(footer_gh_btn)

        self._size_grip = QSizeGrip(root)
        self._size_grip.setFixedSize(14, 14)
        grip_row.addWidget(self._size_grip)
        main_layout.addLayout(grip_row)

        self._on_trim_mode_changed("Full Video")
        self._on_stream_mode_changed("Video + Audio")
        self._refresh_auto_dir_button()

    def is_custom_maximized(self) -> bool:
        return self._is_maximized

    def apply_maximized(self, maximize: bool) -> None:
        if maximize:
            if not self._is_maximized:
                self._restore_geom = self.geometry()
            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                self.setGeometry(screen.availableGeometry())
            self._is_maximized = True
            self._title_bar.max_btn.setText("❐")
            self._size_grip.setVisible(False)
        else:
            self._is_maximized = False
            self.setGeometry(self._restore_geom)
            self._title_bar.max_btn.setText("□")
            self._size_grip.setVisible(True)

    def toggle_maximize(self) -> None:
        self.apply_maximized(not self._is_maximized)

    def _refresh_ffmpeg_badge(self) -> None:
        if find_ffmpeg_location():
            self._ffmpeg_badge.setText("FFmpeg Ready (4K Merge & Trim Enabled)")
            self._ffmpeg_badge.setStyleSheet(
                "background-color: #0F392B; color: #6EE7B7; border: 1px solid #10B981; "
                "border-radius: 10px; padding: 5px 10px; font-size: 11.5px; font-weight: 600;"
            )
        else:
            self._ffmpeg_badge.setText("FFmpeg Not Found (Trim & HD Merge Limited)")
            self._ffmpeg_badge.setStyleSheet(
                "background-color: #3B280D; color: #FCD34D; border: 1px solid #D97706; "
                "border-radius: 10px; padding: 5px 10px; font-size: 11.5px; font-weight: 600;"
            )

    def _refresh_auto_dir_button(self) -> None:
        if self._auto_output_dir:
            self._auto_dir_btn.setStyleSheet(
                "background-color: #2B1F11; color: #FDE68A; border: 1px solid #F59E0B; "
                "border-radius: 10px; padding: 8px 12px; font-size: 12px; font-weight: 700;"
            )
        else:
            self._auto_dir_btn.setStyleSheet(
                "background-color: #161D2B; color: #94A3B8; border: 1px solid #2C364A; "
                "border-radius: 10px; padding: 8px 12px; font-size: 12px; font-weight: 600;"
            )

    def _enable_auto_directory(self) -> None:
        self._auto_output_dir = True
        self._output_dir = str(default_dir_for_stream_mode(self._mode_group.current()))
        self._dir_input.setText(self._output_dir)
        self._refresh_auto_dir_button()

    def _on_stream_mode_changed(self, mode_label: str) -> None:
        is_audio = mode_label == "Audio Only"
        self._quality_group.set_enabled_state(not is_audio)
        if is_audio:
            self._qual_lbl.setText("Audio Output (High-Quality MP3 -> Music)")
            self._download_btn.setText("Download Audio (MP3)")
        else:
            self._qual_lbl.setText("Video Quality (720p – 4K)")
            self._download_btn.setText("Download Selected Video")

        if self._auto_output_dir:
            self._output_dir = str(default_dir_for_stream_mode(mode_label))
            self._dir_input.setText(self._output_dir)

    def _choose_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Download Folder", self._output_dir)
        if chosen:
            self._auto_output_dir = False
            self._output_dir = chosen
            self._dir_input.setText(chosen)
            self._refresh_auto_dir_button()

    def _open_output_directory(self) -> None:
        try:
            open_in_file_manager(self._output_dir)
        except OSError as exc:
            QMessageBox.critical(self, "Cannot Open Folder", str(exc))

    def _start_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            return

        self._is_searching = True
        self._search_generation += 1
        generation = self._search_generation

        self._search_btn.setText("Searching...")
        self._status_lbl.setText(f"Searching YouTube for '{query}'...")
        self._clear_results(f"Searching YouTube for '{query}'...")

        def worker() -> None:
            try:
                results = search_youtube(query, max_results=12)
                self._signals.search_done.emit(generation, results)
            except Exception as exc:  # noqa: BLE001
                self._signals.search_error.emit(generation, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _clear_results(self, message: str = "") -> None:
        self._cards.clear()
        self._thumb_targets.clear()
        while self._results_layout.count():
            item = self._results_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if message:
            lbl = QLabel(message)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #64748B; font-size: 13.5px; padding: 60px 20px;")
            self._results_layout.addWidget(lbl)
            self._results_layout.addStretch()

    def _on_search_done(self, generation: int, results: list) -> None:
        if generation != self._search_generation:
            return
        self._is_searching = False
        self._search_btn.setEnabled(True)
        self._search_btn.setText("Search")

        self._results_count_lbl.setText(f"{len(results)} video(s)")
        if not results:
            self._clear_results("No videos found. Try another keyword or paste a direct URL.")
            self._status_lbl.setText("No results found.")
            return

        self._results_container.setUpdatesEnabled(False)
        try:
            self._clear_results()
            for video in results:
                card = VideoResultCard(video)
                card.selected.connect(self._select_video)
                self._cards.append(card)
                self._results_layout.addWidget(card)

                if video.thumbnail_url:
                    if video.thumbnail_url in self._thumb_cache:
                        card.set_thumbnail_pixmap(self._thumb_cache[video.thumbnail_url])
                    else:
                        self._thumb_targets[video.thumbnail_url] = card
                        self._fetch_thumbnail_async(generation, video.thumbnail_url)

            self._results_layout.addStretch()
            self._select_video(results[0])
        finally:
            self._results_container.setUpdatesEnabled(True)
        self._status_lbl.setText(f"Found {len(results)} result(s). Adjust options and click Download.")

    def _on_search_error(self, generation: int, err_msg: str) -> None:
        self._is_searching = False
        self._search_btn.setEnabled(True)
        self._search_btn.setText("Search")
        if generation == self._search_generation:
            self._clear_results("Search failed.")
            self._status_lbl.setText("Search failed.")
            QMessageBox.critical(self, "Search Error", err_msg)

    def _fetch_thumbnail_async(self, generation: int, url: str) -> None:
        def worker() -> None:
            try:
                resp = self._thumb_session.get(url, timeout=6)
                resp.raise_for_status()
                qimg = QImage()
                if qimg.loadFromData(resp.content):
                    self._signals.thumb_ready.emit(generation, url, qimg)
                else:
                    self._signals.thumb_failed.emit(generation, url)
            except Exception:  # noqa: BLE001
                self._signals.thumb_failed.emit(generation, url)

        self._thumb_pool.submit(worker)

    def _on_thumb_ready(self, generation: int, url: str, qimg: object) -> None:
        if generation != self._search_generation:
            return
        if isinstance(qimg, QImage) and not qimg.isNull():
            pix = QPixmap.fromImage(qimg)
            self._thumb_cache[url] = pix
            card = self._thumb_targets.get(url)
            if card is not None:
                card.set_thumbnail_pixmap(pix)

    def _on_thumb_failed(self, generation: int, url: str) -> None:
        if generation != self._search_generation:
            return
        card = self._thumb_targets.get(url)
        if card is not None:
            card.thumb_label.setText("No Preview")

    def _select_video(self, video: VideoResult) -> None:
        self._selected_video = video
        for card in self._cards:
            card.set_selected(card.video.url == video.url)

        self._selected_title_lbl.setText(video.title)
        self._selected_meta_lbl.setText(f"{video.channel}  •  Duration: {video.duration_text}")
        self._download_btn.setEnabled(not self._is_downloading)

        dur = video.duration_seconds if video.duration_seconds and video.duration_seconds > 1 else 600.0
        self._trim_slider.set_duration(dur, reset_handles=True)
        self._sync_trim_labels(*self._trim_slider.range_values())

    def _on_trim_mode_changed(self, mode: str) -> None:
        trim_active = mode == "Trim Part"
        self._trim_slider.set_trim_enabled(trim_active)
        self._start_input.setEnabled(trim_active)
        self._end_input.setEnabled(trim_active)
        self._sync_trim_labels(*self._trim_slider.range_values())

    def _on_slider_range_changed(self, start_sec: float, end_sec: float) -> None:
        self._sync_trim_labels(start_sec, end_sec)

    def _sync_trim_labels(self, start_sec: float, end_sec: float) -> None:
        self._syncing_trim = True
        try:
            self._start_input.setText(format_duration(start_sec))
            self._end_input.setText(format_duration(end_sec))
            if self._trim_mode_group.current() == "Trim Part":
                self._clip_len_lbl.setText(format_duration(max(0.0, end_sec - start_sec)))
            else:
                self._clip_len_lbl.setText("Full")
        finally:
            self._syncing_trim = False

    def _on_text_range_edited(self) -> None:
        if self._syncing_trim or self._trim_mode_group.current() != "Trim Part":
            return
        try:
            s = parse_timestamp(self._start_input.text())
            e = parse_timestamp(self._end_input.text())
            if e <= s:
                return
            if self._selected_video and self._selected_video.duration_seconds:
                max_dur = self._selected_video.duration_seconds
                s = max(0.0, min(s, max_dur - 0.5))
                e = max(s + 0.5, min(e, max_dur))
            else:
                self._trim_slider.set_duration(max(e, 60.0), reset_handles=False)
            self._trim_slider.set_range(s, e)
            self._sync_trim_labels(s, e)
        except ValueError:
            # Revert invalid edits back to current slider bounds.
            self._sync_trim_labels(*self._trim_slider.range_values())

    def _get_trim_range(self) -> Optional[tuple[float, float]]:
        if self._trim_mode_group.current() != "Trim Part":
            return None
        s = parse_timestamp(self._start_input.text())
        e = parse_timestamp(self._end_input.text())
        if e <= s:
            raise ValueError("Trim End time must be greater than Start time.")
        return (s, e)

    def _start_download(self) -> None:
        if not self._selected_video or self._is_downloading:
            return

        try:
            trim_range = self._get_trim_range()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Trim Range", str(exc))
            return

        video = self._selected_video
        quality = self._quality_group.current()
        stream_mode = self._mode_group.current()
        output_dir = self._output_dir

        self._is_downloading = True
        self._cancel_requested.clear()
        self._download_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._progress_bar.set_progress(0.0, animate=False)
        self._metrics_lbl.setText("Starting...")
        if stream_mode == "Audio Only":
            self._status_lbl.setText("Preparing Audio Only (MP3)...")
        else:
            self._status_lbl.setText(f"Preparing {quality} ({stream_mode})...")

        def worker() -> None:
            try:
                saved_dir, final_file = download_video(
                    url=video.url,
                    output_dir=output_dir,
                    quality_label=quality,
                    stream_mode_label=stream_mode,
                    on_progress=lambda p: self._signals.download_progress.emit(p),
                    is_cancelled=self._cancel_requested.is_set,
                    trim_range=trim_range,
                )
                self._signals.download_done.emit(
                    video.title,
                    str(saved_dir),
                    str(final_file) if final_file else "",
                )
            except DownloadCancelled:
                self._signals.download_cancelled.emit(video.title)
            except Exception as exc:  # noqa: BLE001
                self._signals.download_error.emit(str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_download(self) -> None:
        if self._is_downloading:
            self._cancel_requested.set()
            self._cancel_btn.setEnabled(False)
            self._status_lbl.setText("Cancelling download...")

    def _on_download_progress(self, prog: DownloadProgress) -> None:
        self._progress_bar.set_progress(prog.percent / 100.0)
        if prog.status == "processing":
            self._status_lbl.setText(f"Merging / trimming with FFmpeg: {prog.filename}")
            self._metrics_lbl.setText("Processing...")
        elif prog.status == "completed":
            self._status_lbl.setText(f"Finalized: {prog.filename}")
            self._metrics_lbl.setText("100%")
        else:
            self._status_lbl.setText(f"Downloading: {prog.filename}")
            self._metrics_lbl.setText(f"{prog.percent:.1f}%  |  {prog.speed_text}  |  ETA {prog.eta_text}")

    def _reveal_in_explorer(self, saved_dir: str, final_file: str) -> None:
        try:
            open_in_file_manager(saved_dir, final_file or None)
        except OSError:
            pass

    def _on_download_done(self, title: str, saved_dir: str, final_file: str) -> None:
        self._is_downloading = False
        self._download_btn.setEnabled(self._selected_video is not None)
        self._cancel_btn.setEnabled(False)
        self._progress_bar.set_progress(1.0)
        self._metrics_lbl.setText("Complete")
        self._status_lbl.setText(f"Saved '{title}' to {saved_dir}")
        self._reveal_in_explorer(saved_dir, final_file)

    def _on_download_cancelled(self, title: str) -> None:
        self._is_downloading = False
        self._download_btn.setEnabled(self._selected_video is not None)
        self._cancel_btn.setEnabled(False)
        self._progress_bar.set_progress(0.0)
        self._metrics_lbl.setText("Cancelled")
        self._status_lbl.setText(f"Cancelled: {title}")

    def _on_download_error(self, err_msg: str) -> None:
        self._is_downloading = False
        self._download_btn.setEnabled(self._selected_video is not None)
        self._cancel_btn.setEnabled(False)
        self._progress_bar.set_progress(0.0)
        self._metrics_lbl.setText("Failed")
        self._status_lbl.setText("Download failed.")
        QMessageBox.critical(self, "Download Error", err_msg)

    # --- Terminal, Options & User-Permissioned Engine Updates ---

    def is_terminal_visible(self) -> bool:
        return self._show_terminal

    def set_terminal_visible(self, visible: bool) -> None:
        self._show_terminal = bool(visible)
        self._terminal_panel.setVisible(self._show_terminal)
        if self._options_dialog is not None and self._options_dialog.isVisible():
            self._options_dialog.refresh_state()

    def _clear_terminal_logs(self) -> None:
        clear_log_history()
        self._terminal_view.clear()

    def _append_terminal_line(self, line: str) -> None:
        self._terminal_view.appendPlainText(line)
        sb = self._terminal_view.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def get_update_channel(self) -> str:
        return self._update_channel

    def set_update_channel(self, channel: str) -> None:
        self._update_channel = "nightly" if channel == "nightly" else "stable"

    def is_update_busy(self) -> bool:
        return self._is_checking_updates or self._is_updating_engine

    def get_update_status_snapshot(self) -> dict:
        if "ytdlp_version" not in self._update_status_snapshot:
            try:
                base = get_installed_engine_versions()
                base["status_note"] = self._update_status_snapshot.get("status_note", "")
                return base
            except Exception:  # noqa: BLE001
                return self._update_status_snapshot
        return self._update_status_snapshot

    def _open_options_dialog(self) -> None:
        dlg = EngineOptionsDialog(self)
        self._options_dialog = dlg
        dlg.exec()
        self._options_dialog = None

    def trigger_update_check(self, auto_triggered: bool = False) -> None:
        if self._is_checking_updates or self._is_updating_engine:
            return
        self._is_checking_updates = True
        if self._options_dialog is not None:
            self._options_dialog.refresh_state()
        channel = self._update_channel

        def worker() -> None:
            info = check_engine_updates(channel)
            self._signals.update_check_done.emit(info, auto_triggered)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_check_done(self, info: dict, auto_triggered: bool) -> None:
        self._is_checking_updates = False
        self._update_status_snapshot = info
        has_ytdlp = bool(info.get("ytdlp_update_available") and info.get("ytdlp_download_url"))
        has_ffmpeg = bool(info.get("ffmpeg_update_available") and info.get("ffmpeg_download_url"))

        if has_ytdlp or has_ffmpeg:
            self._title_bar.options_btn.setText("Options •")
            self._title_bar.options_btn.setStyleSheet(
                "background-color: #2B1F11; color: #FCD34D; border: 1px solid #F59E0B; "
                "border-radius: 9px; padding: 0 10px; font-size: 11.5px; font-weight: 800;"
            )
        else:
            self._title_bar.options_btn.setText("Options")
            self._title_bar.options_btn.setStyleSheet(
                "background-color: #161D2B; color: #F8FAFC; border: 1px solid #2B3548; "
                "border-radius: 9px; padding: 0 10px; font-size: 11.5px; font-weight: 700;"
            )

        if self._options_dialog is not None:
            self._options_dialog.refresh_state()

        if has_ytdlp or has_ffmpeg:
            details = []
            if has_ytdlp:
                details.append(f"yt-dlp: {info.get('ytdlp_version')} -> {info.get('ytdlp_latest')}")
            if has_ffmpeg:
                details.append(f"FFmpeg: {info.get('ffmpeg_version')} -> {info.get('ffmpeg_latest')}")
            reply = QMessageBox.question(
                self,
                "Engine Update Available",
                "A newer native engine version is available:\n\n"
                + "\n".join(details)
                + "\n\nDo you allow YT Unlocked to download and install the update now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._install_updates(info)
        elif not auto_triggered:
            QMessageBox.information(
                self,
                "Engine Up to Date",
                str(info.get("status_note") or "yt-dlp and FFmpeg are up to date."),
            )

    def _install_updates(self, info: dict) -> None:
        if self._is_updating_engine:
            return
        self._is_updating_engine = True
        self._status_lbl.setText("Updating engine components...")
        if self._options_dialog is not None:
            self._options_dialog.refresh_state()

        def worker() -> None:
            msgs: list[str] = []
            try:
                if info.get("ytdlp_update_available") and info.get("ytdlp_download_url"):
                    msgs.append(install_ytdlp_update(str(info["ytdlp_download_url"])))
                if info.get("ffmpeg_update_available") and info.get("ffmpeg_download_url"):
                    msgs.append(install_ffmpeg_update(str(info["ffmpeg_download_url"])))
                self._signals.update_install_done.emit(True, "\n".join(msgs) or "Engine updated.")
            except Exception as exc:  # noqa: BLE001
                self._signals.update_install_done.emit(False, f"Engine update failed: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_install_done(self, ok: bool, message: str) -> None:
        self._is_updating_engine = False
        self._refresh_ffmpeg_badge()
        refreshed = get_installed_engine_versions()
        self._update_status_snapshot = {**self._update_status_snapshot, **refreshed, "status_note": message}
        self._status_lbl.setText(message.splitlines()[0])
        if self._options_dialog is not None:
            self._options_dialog.refresh_state()
        if ok:
            self._title_bar.options_btn.setText("Options")
            self._title_bar.options_btn.setStyleSheet(
                "background-color: #161D2B; color: #F8FAFC; border: 1px solid #2B3548; "
                "border-radius: 9px; padding: 0 10px; font-size: 11.5px; font-weight: 700;"
            )
            QMessageBox.information(self, "Update Complete", message)
        else:
            QMessageBox.warning(self, "Update Failed", message)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(GLOBAL_QSS)

    window = YouTubeStudioWindow()
    window.show()
    window.apply_maximized(True)
    app.processEvents()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

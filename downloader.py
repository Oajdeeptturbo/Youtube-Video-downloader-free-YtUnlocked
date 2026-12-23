"""Backend engine for searching, trimming, and downloading YouTube videos via yt-dlp."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import ctypes
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Iterator, Optional
from urllib.parse import urlparse
import uuid
import zipfile

import requests


GITHUB_REPO_URL = "https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked"
YTDLP_RELEASE_URLS: dict[str, str] = {
    "stable": "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
    "nightly": "https://api.github.com/repos/yt-dlp/yt-dlp-nightly-builds/releases/latest",
}
FFMPEG_RELEASE_URL = "https://api.github.com/repos/GyanD/codexffmpeg/releases/latest"

_LOG_LOCK = threading.Lock()
_LOG_BUFFER: deque[str] = deque(maxlen=400)
_LOG_CALLBACK: Optional[Callable[[str], None]] = None


def set_log_callback(callback: Optional[Callable[[str], None]]) -> None:
    """Register a UI callback to receive formatted terminal log lines."""
    global _LOG_CALLBACK
    with _LOG_LOCK:
        _LOG_CALLBACK = callback


def get_log_history() -> list[str]:
    """Return buffered terminal log lines."""
    with _LOG_LOCK:
        return list(_LOG_BUFFER)


def clear_log_history() -> None:
    """Clear stored terminal log lines."""
    with _LOG_LOCK:
        _LOG_BUFFER.clear()


def emit_log(tag: str, message: object) -> None:
    """Append timestamped log lines to buffer and forward to registered callback."""
    text = str(message or "").replace("\r", "\n")
    if not text.strip():
        return
    stamp = datetime.now().strftime("%H:%M:%S")
    emitted: list[str] = []
    cb: Optional[Callable[[str], None]] = None
    with _LOG_LOCK:
        for part in text.splitlines():
            line = part.rstrip()
            if not line.strip():
                continue
            formatted = f"[{stamp}] [{tag}] {line}"
            _LOG_BUFFER.append(formatted)
            emitted.append(formatted)
        cb = _LOG_CALLBACK

    if cb is not None:
        for line in emitted:
            try:
                cb(line)
            except Exception:  # noqa: BLE001
                pass


class _YtdlpLogger:
    """Forward yt-dlp library messages cleanly into the optional terminal drawer."""

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return
        emit_log("yt-dlp", msg)

    def info(self, msg: str) -> None:
        emit_log("yt-dlp", msg)

    def warning(self, msg: str) -> None:
        emit_log("WARN", msg)

    def error(self, msg: str) -> None:
        emit_log("ERROR", msg)


def _create_no_window_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def get_user_bin_dir() -> Path:
    """Writable per-user binary override directory for permissioned yt-dlp/ffmpeg updates."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "YT Unlocked" / "bin"
    return Path.home() / ".local" / "share" / "yt-unlocked" / "bin"


def _get_yt_dlp() -> Any:
    """Lazy-load yt_dlp so GUI startup stays instantaneous."""
    import yt_dlp  # noqa: PLC0415

    return yt_dlp


class DownloadCancelled(Exception):
    """Raised inside yt-dlp progress hook when the user cancels a download."""


@dataclass(frozen=True)
class VideoResult:
    """Metadata for a single YouTube search result or direct URL target."""

    video_id: str
    title: str
    url: str
    channel: str
    duration_seconds: Optional[float]
    duration_text: str
    view_count_text: str
    thumbnail_url: Optional[str]


@dataclass(frozen=True)
class DownloadProgress:
    """Progress snapshot emitted while downloading or post-processing."""

    status: str
    percent: float
    speed_text: str
    eta_text: str
    filename: str


QUALITY_HEIGHTS: dict[str, int] = {
    "720p": 720,
    "1080p": 1080,
    "2K (1440p)": 1440,
    "4K (2160p)": 2160,
}

STREAM_MODES: dict[str, str] = {
    "Video + Audio": "video_audio",
    "Video Only": "video_only",
    "Audio Only": "audio_only",
}

_KNOWN_FOLDER_GUIDS: dict[str, str] = {
    "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
}


def get_windows_media_dir(kind: str) -> Path:
    """Resolve the OS Videos/Movies or Music folder across Windows, macOS, Linux, and Android."""
    normalized = kind.lower().strip()
    is_music = normalized == "music"
    resolved: Optional[Path] = None

    if sys.platform == "win32" and normalized in _KNOWN_FOLDER_GUIDS:
        try:
            guid_bytes = uuid.UUID(_KNOWN_FOLDER_GUIDS[normalized]).bytes_le
            guid_buf = ctypes.create_string_buffer(guid_bytes)
            path_ptr = ctypes.c_wchar_p()
            shget = ctypes.windll.shell32.SHGetKnownFolderPath
            hr = shget(guid_buf, 0, None, ctypes.byref(path_ptr))
            if hr == 0 and path_ptr.value:
                resolved = Path(path_ptr.value)
            if path_ptr.value:
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:  # noqa: BLE001
            resolved = None
    elif sys.platform == "darwin":
        resolved = Path.home() / ("Music" if is_music else "Movies")
    else:
        # Android Termux shared storage or standard Linux/XDG user folders.
        termux_dir = Path.home() / "storage" / ("music" if is_music else "movies")
        if termux_dir.exists():
            resolved = termux_dir

    if resolved is None:
        resolved = Path.home() / ("Music" if is_music else "Videos")

    try:
        resolved.mkdir(parents=True, exist_ok=True)
        return resolved
    except OSError:
        local_fallback = Path.cwd() / ("Music" if is_music else "Videos")
        try:
            local_fallback.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return local_fallback


def open_in_file_manager(folder_path: str | Path, file_path: Optional[str | Path] = None) -> None:
    """Open the download folder (and highlight file when supported) on any OS."""
    folder = Path(folder_path)
    folder.mkdir(parents=True, exist_ok=True)
    target_file = Path(file_path).resolve() if file_path else None

    if sys.platform == "win32":
        if target_file and target_file.exists():
            subprocess.Popen(["explorer", "/select,", str(target_file)])
        else:
            os.startfile(str(folder))
        return

    if sys.platform == "darwin":
        if target_file and target_file.exists():
            subprocess.Popen(["open", "-R", str(target_file)])
        else:
            subprocess.Popen(["open", str(folder)])
        return

    for opener in ("xdg-open", "termux-open", "gio"):
        exe = shutil.which(opener)
        if exe:
            args = [exe, "open", str(folder)] if opener == "gio" else [exe, str(folder)]
            subprocess.Popen(args)
            return


def default_dir_for_stream_mode(stream_mode_label: str) -> Path:
    """Return Windows Music folder for Audio Only, or Windows Videos folder otherwise."""
    mode = STREAM_MODES.get(stream_mode_label, "video_audio")
    return get_windows_media_dir("music" if mode == "audio_only" else "videos")


def _bundled_bin_dirs() -> list[Path]:
    """Return candidate directories for bundled binaries (FFmpeg, Node.js, Deno)."""
    candidates: list[Path] = []
    user_bin = get_user_bin_dir()
    if user_bin.exists():
        candidates.append(user_bin)
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "bin")
            candidates.append(Path(meipass))
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "bin")
        candidates.append(exe_dir)

    project_dir = Path(__file__).resolve().parent
    candidates.append(project_dir / "bin")
    candidates.append(project_dir)
    return candidates


def detect_js_runtimes() -> dict[str, dict[str, str]]:
    """Detect bundled or system JS runtimes (Deno, Node.js, Bun, QuickJS)."""
    runtimes: dict[str, dict[str, str]] = {}
    bin_dirs = _bundled_bin_dirs()

    deno_candidates = [str(d / name) for d in bin_dirs for name in ("deno.exe", "deno")] + [
        shutil.which("deno"),
        str(Path.home() / ".deno" / "bin" / "deno.exe"),
        str(Path.home() / ".deno" / "bin" / "deno"),
        str(Path.home() / "AppData" / "Local" / "Programs" / "deno" / "deno.exe"),
    ]
    for path in deno_candidates:
        if path and Path(path).is_file():
            runtimes["deno"] = {"path": str(Path(path).resolve())}
            break

    node_candidates = [str(d / name) for d in bin_dirs for name in ("node.exe", "node")] + [
        shutil.which("node"),
        r"C:\Program Files\nodejs\node.exe",
        r"C:\Program Files (x86)\nodejs\node.exe",
        str(Path.home() / "AppData" / "Local" / "Programs" / "nodejs" / "node.exe"),
        "/opt/homebrew/bin/node",
        "/usr/local/bin/node",
    ]
    for path in node_candidates:
        if path and Path(path).is_file():
            runtimes["node"] = {"path": str(Path(path).resolve())}
            break

    bun_candidates = [
        shutil.which("bun"),
        str(Path.home() / ".bun" / "bin" / "bun.exe"),
        str(Path.home() / ".bun" / "bin" / "bun"),
    ]
    for path in bun_candidates:
        if path and Path(path).is_file():
            runtimes["bun"] = {"path": str(Path(path).resolve())}
            break

    qjs_path = shutil.which("qjs")
    if qjs_path and Path(qjs_path).is_file():
        runtimes["quickjs"] = {"path": str(Path(qjs_path).resolve())}

    return runtimes


def find_ffmpeg_location() -> Optional[str]:
    """Locate ffmpeg either bundled with the app, in ./bin, or on PATH."""
    for folder in _bundled_bin_dirs():
        if (folder / "ffmpeg.exe").is_file() or (folder / "ffmpeg").is_file():
            return str(folder)

    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return str(Path(system_ffmpeg).resolve().parent)

    return None


def is_url(text: str) -> bool:
    """Return True if the user input looks like an HTTP(S) URL."""
    parsed = urlparse(text.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def format_duration(seconds: Optional[float | int]) -> str:
    """Format duration in seconds as HH:MM:SS or MM:SS."""
    if seconds is None:
        return "Live / Unknown"
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_timestamp(value: str) -> float:
    """Parse seconds, MM:SS, or HH:MM:SS into a non-negative float."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Timestamp cannot be empty.")

    if re.fullmatch(r"\d+(\.\d+)?", cleaned):
        return float(cleaned)

    parts = cleaned.split(":")
    if len(parts) == 2:
        minutes, secs = parts
        return int(minutes) * 60 + float(secs)
    if len(parts) == 3:
        hours, minutes, secs = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(secs)

    raise ValueError(f"Invalid timestamp '{value}'. Use SS, MM:SS, or HH:MM:SS.")


def format_views(view_count: Optional[int]) -> str:
    """Format integer view count into a compact human-readable string."""
    if view_count is None:
        return ""
    if view_count >= 1_000_000_000:
        return f"{view_count / 1_000_000_000:.1f}B views"
    if view_count >= 1_000_000:
        return f"{view_count / 1_000_000:.1f}M views"
    if view_count >= 1_000:
        return f"{view_count / 1_000:.1f}K views"
    return f"{view_count} views"


def _pick_thumbnail(entry: dict) -> Optional[str]:
    if entry.get("thumbnail"):
        return str(entry["thumbnail"])
    thumbnails = entry.get("thumbnails") or []
    if thumbnails:
        return str(thumbnails[-1].get("url") or thumbnails[0].get("url") or "") or None
    video_id = entry.get("id")
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return None


def _entry_to_result(entry: dict) -> VideoResult:
    video_id = str(entry.get("id") or "")
    url = entry.get("webpage_url") or entry.get("url") or ""
    if url and not url.startswith("http") and video_id:
        url = f"https://www.youtube.com/watch?v={video_id}"
    elif not url and video_id:
        url = f"https://www.youtube.com/watch?v={video_id}"

    raw_dur = entry.get("duration")
    duration_seconds = float(raw_dur) if raw_dur is not None else None

    channel = (
        entry.get("channel")
        or entry.get("uploader")
        or entry.get("uploader_id")
        or "Unknown channel"
    )
    return VideoResult(
        video_id=video_id,
        title=str(entry.get("title") or "Untitled video"),
        url=str(url),
        channel=str(channel),
        duration_seconds=duration_seconds,
        duration_text=format_duration(duration_seconds),
        view_count_text=format_views(entry.get("view_count")),
        thumbnail_url=_pick_thumbnail(entry),
    )


_SEARCH_SESSION = requests.Session()
_SEARCH_SESSION.headers.update(
    {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
)
try:
    import urllib3.util.connection as _urllib3_conn

    _urllib3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:  # noqa: BLE001
    pass

_INITIAL_DATA_RE = re.compile(r"var ytInitialData\s*=\s*(\{.*?\});</script>")
_SEARCH_CACHE: dict[str, tuple[float, list[VideoResult]]] = {}
_SEARCH_CACHE_TTL = 300.0
_WARMUP_LOCK = threading.Lock()
_WARMUP_DONE = False


def _parse_ver_nums(ver_str: str) -> tuple[int, ...]:
    cleaned = ver_str.strip().lstrip("vV")
    nums = [int(m) for m in re.findall(r"\d+", cleaned)]
    return tuple(nums)


def is_version_newer(current_ver: str, remote_ver: str) -> bool:
    """Return True if remote_ver is strictly newer than current_ver."""
    c_nums = _parse_ver_nums(current_ver)
    r_nums = _parse_ver_nums(remote_ver)
    if not r_nums:
        return False
    if not c_nums:
        return True
    max_len = max(len(c_nums), len(r_nums))
    c_pad = c_nums + (0,) * (max_len - len(c_nums))
    r_pad = r_nums + (0,) * (max_len - len(r_nums))
    return r_pad > c_pad


def get_external_ytdlp_exe() -> Optional[Path]:
    """Return user-updated yt-dlp binary if present and newer than bundled yt_dlp."""
    exe_name = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
    candidate = get_user_bin_dir() / exe_name
    if not candidate.is_file():
        return None
    try:
        proc = subprocess.run(
            [str(candidate), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_create_no_window_flags(),
        )
        ext_ver = proc.stdout.strip().splitlines()[0].strip() if proc.returncode == 0 and proc.stdout.strip() else ""
        if not ext_ver:
            return None
        bundled_ver = str(getattr(_get_yt_dlp().version, "__version__", "0"))
        if is_version_newer(bundled_ver, ext_ver) or ext_ver == bundled_ver:
            return candidate
    except Exception:  # noqa: BLE001
        return None
    return None


def get_installed_engine_versions() -> dict[str, str]:
    """Return installed yt-dlp and FFmpeg versions & sources."""
    ytdlp_source = "Bundled"
    ytdlp_ver = str(getattr(_get_yt_dlp().version, "__version__", "Unknown"))

    exe_name = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
    ext_candidate = get_user_bin_dir() / exe_name
    if ext_candidate.is_file():
        try:
            proc = subprocess.run(
                [str(ext_candidate), "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=_create_no_window_flags(),
            )
            ext_ver = proc.stdout.strip().splitlines()[0].strip() if proc.returncode == 0 and proc.stdout.strip() else ""
            if ext_ver and (is_version_newer(ytdlp_ver, ext_ver) or ext_ver == ytdlp_ver):
                ytdlp_ver = ext_ver
                ytdlp_source = "User-Updated"
        except Exception:  # noqa: BLE001
            pass

    ffmpeg_ver = "Not found"
    ffmpeg_source = "Unavailable"
    ffmpeg_dir = find_ffmpeg_location()
    if ffmpeg_dir:
        ff_exe = Path(ffmpeg_dir) / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        if ff_exe.is_file():
            ffmpeg_source = "User-Updated" if Path(ffmpeg_dir) == get_user_bin_dir() else "Bundled"
            try:
                proc = subprocess.run(
                    [str(ff_exe), "-version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=_create_no_window_flags(),
                )
                first = proc.stdout.splitlines()[0].strip() if proc.stdout else ""
                if first.lower().startswith("ffmpeg version "):
                    ffmpeg_ver = first[len("ffmpeg version "):].split(" Copyright")[0].strip()
                elif first:
                    ffmpeg_ver = first
            except Exception:  # noqa: BLE001
                ffmpeg_ver = "Detected"

    return {
        "ytdlp_version": ytdlp_ver,
        "ytdlp_source": ytdlp_source,
        "ffmpeg_version": ffmpeg_ver,
        "ffmpeg_source": ffmpeg_source,
    }


def check_engine_updates(channel: str = "stable") -> dict[str, Any]:
    """Query GitHub releases for latest yt-dlp and FFmpeg versions."""
    norm_channel = "nightly" if channel.lower() == "nightly" else "stable"
    versions = get_installed_engine_versions()
    emit_log(
        "update",
        f"Installed yt-dlp: {versions['ytdlp_version']} ({versions['ytdlp_source']}) | FFmpeg: {versions['ffmpeg_version']} ({versions['ffmpeg_source']})",
    )
    emit_log("update", f"Checking latest {norm_channel} yt-dlp & FFmpeg releases...")

    ytdlp_latest: Optional[str] = None
    ytdlp_asset_url: Optional[str] = None
    ffmpeg_latest: Optional[str] = None
    ffmpeg_asset_url: Optional[str] = None

    headers = {"Accept": "application/vnd.github+json", "User-Agent": "YT-Unlocked-Windows"}
    try:
        r = _SEARCH_SESSION.get(YTDLP_RELEASE_URLS[norm_channel], headers=headers, timeout=(5, 10))
        if r.ok:
            data = r.json()
            ytdlp_latest = str(data.get("tag_name") or "").strip() or None
            target_asset = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
            for asset in data.get("assets") or []:
                if str(asset.get("name") or "") == target_asset:
                    ytdlp_asset_url = str(asset.get("browser_download_url") or "") or None
                    break
    except Exception as exc:  # noqa: BLE001
        emit_log("WARN", f"yt-dlp update check failed: {exc}")

    try:
        r_ff = _SEARCH_SESSION.get(FFMPEG_RELEASE_URL, headers=headers, timeout=(5, 10))
        if r_ff.ok:
            data_ff = r_ff.json()
            ffmpeg_latest = str(data_ff.get("tag_name") or "").strip() or None
            for asset in data_ff.get("assets") or []:
                name = str(asset.get("name") or "").lower()
                if name.endswith("essentials_build.zip") or name.endswith("full_build.zip"):
                    if "essentials_build.zip" in name:
                        ffmpeg_asset_url = str(asset.get("browser_download_url") or "") or None
                        break
                    if not ffmpeg_asset_url:
                        ffmpeg_asset_url = str(asset.get("browser_download_url") or "") or None
    except Exception as exc:  # noqa: BLE001
        emit_log("WARN", f"FFmpeg update check failed: {exc}")

    ytdlp_newer = bool(ytdlp_latest and is_version_newer(versions["ytdlp_version"], ytdlp_latest))
    ff_installed_head = versions["ffmpeg_version"].split("-")[0]
    ffmpeg_newer = bool(
        ffmpeg_latest
        and versions["ffmpeg_version"] not in {"Not found", "Detected"}
        and is_version_newer(ff_installed_head, ffmpeg_latest)
    )

    if ytdlp_latest is None and ffmpeg_latest is None:
        note = "Could not reach GitHub releases (offline or rate-limited)."
    elif ytdlp_newer or ffmpeg_newer:
        parts = []
        if ytdlp_newer:
            parts.append(f"yt-dlp {ytdlp_latest}")
        if ffmpeg_newer:
            parts.append(f"FFmpeg {ffmpeg_latest}")
        note = "Update available: " + ", ".join(parts)
    else:
        note = f"yt-dlp ({versions['ytdlp_version']}) and FFmpeg ({ff_installed_head}) are up to date."

    emit_log("update", note)
    return {
        **versions,
        "channel": norm_channel,
        "ytdlp_latest": ytdlp_latest,
        "ytdlp_update_available": ytdlp_newer,
        "ytdlp_download_url": ytdlp_asset_url,
        "ffmpeg_latest": ffmpeg_latest,
        "ffmpeg_update_available": ffmpeg_newer,
        "ffmpeg_download_url": ffmpeg_asset_url,
        "checked_at": datetime.now().strftime("%H:%M:%S"),
        "status_note": note,
    }


def install_ytdlp_update(download_url: str) -> str:
    """Download updated yt-dlp binary into user bin dir after user permission."""
    dest_dir = get_user_bin_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    exe_name = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
    dest = dest_dir / exe_name
    tmp = dest_dir / f"{exe_name}.tmp"
    emit_log("update", f"Downloading yt-dlp update to {dest}...")
    with _SEARCH_SESSION.get(download_url, stream=True, timeout=(10, 60)) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=131072):
                if chunk:
                    f.write(chunk)
    os.replace(tmp, dest)
    ver_info = get_installed_engine_versions()
    msg = f"Updated yt-dlp to {ver_info['ytdlp_version']}"
    emit_log("update", msg)
    return msg


def install_ffmpeg_update(download_url: str) -> str:
    """Download & extract ffmpeg.exe (+ ffprobe.exe) into user bin dir after user permission."""
    dest_dir = get_user_bin_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    emit_log("update", "Downloading FFmpeg release archive...")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
        tmp_zip_path = Path(tmp_zip.name)
    try:
        with _SEARCH_SESSION.get(download_url, stream=True, timeout=(10, 120)) as resp:
            resp.raise_for_status()
            with open(tmp_zip_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=262144):
                    if chunk:
                        f.write(chunk)

        extracted = 0
        with zipfile.ZipFile(tmp_zip_path, "r") as zf:
            for member in zf.namelist():
                base = Path(member).name.lower()
                if base in {"ffmpeg.exe", "ffprobe.exe"}:
                    target = dest_dir / base
                    tmp_out = dest_dir / f"{base}.tmp"
                    with zf.open(member) as src, open(tmp_out, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.replace(tmp_out, target)
                    extracted += 1
        if extracted == 0:
            raise RuntimeError("No ffmpeg.exe found in downloaded archive.")
        ver_info = get_installed_engine_versions()
        msg = f"Updated FFmpeg to {ver_info['ffmpeg_version']}"
        emit_log("update", msg)
        return msg
    finally:
        try:
            tmp_zip_path.unlink(missing_ok=True)
        except OSError:
            pass


def warmup_backend() -> None:
    """Pre-warm YouTube TLS connection and lazy-import yt_dlp in the background."""
    global _WARMUP_DONE
    with _WARMUP_LOCK:
        if _WARMUP_DONE:
            return
        _WARMUP_DONE = True
    emit_log("engine", "Warming up native YouTube & yt-dlp backend...")
    try:
        _SEARCH_SESSION.get("https://www.youtube.com/generate_204", timeout=(3.5, 5))
    except Exception:  # noqa: BLE001
        pass
    try:
        _get_yt_dlp()
        emit_log("engine", "Backend engine ready.")
    except Exception as exc:  # noqa: BLE001
        emit_log("ERROR", f"Backend warmup failed: {exc}")


def _iter_video_renderers(node: object) -> Iterator[dict]:
    if isinstance(node, dict):
        for key in ("videoRenderer", "compactVideoRenderer"):
            renderer = node.get(key)
            if isinstance(renderer, dict):
                yield renderer
                return
        for val in node.values():
            yield from _iter_video_renderers(val)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_video_renderers(item)


def _runs_text(obj: object) -> str:
    if not isinstance(obj, dict):
        return ""
    if obj.get("simpleText"):
        return str(obj["simpleText"])
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict))
    return ""


def _parse_search_json(data: dict, max_results: int) -> list[VideoResult]:
    results: list[VideoResult] = []
    seen_ids: set[str] = set()

    for vr in _iter_video_renderers(data):
        vid = str(vr.get("videoId") or "")
        if not vid or vid in seen_ids:
            continue
        seen_ids.add(vid)

        title = _runs_text(vr.get("title")) or "Untitled video"
        channel = (
            _runs_text(vr.get("ownerText"))
            or _runs_text(vr.get("longBylineText"))
            or _runs_text(vr.get("shortBylineText"))
            or "Unknown channel"
        )

        dur_text_raw = _runs_text(vr.get("lengthText")).strip()
        duration_seconds: Optional[float] = None
        if dur_text_raw:
            try:
                duration_seconds = parse_timestamp(dur_text_raw)
            except ValueError:
                duration_seconds = None
        duration_text = dur_text_raw if dur_text_raw else "Live / Unknown"

        view_raw = (
            _runs_text(vr.get("shortViewCountText"))
            or _runs_text(vr.get("viewCountText"))
        ).strip()
        if view_raw and "view" not in view_raw.lower() and "watching" not in view_raw.lower():
            view_count_text = f"{view_raw} views"
        else:
            view_count_text = view_raw

        thumbs = ((vr.get("thumbnail") or {}).get("thumbnails") or [])
        thumb_url = None
        if thumbs:
            thumb_url = str(thumbs[-1].get("url") or thumbs[0].get("url") or "") or None
        if not thumb_url:
            thumb_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        results.append(
            VideoResult(
                video_id=vid,
                title=title,
                url=f"https://www.youtube.com/watch?v={vid}",
                channel=channel,
                duration_seconds=duration_seconds,
                duration_text=duration_text,
                view_count_text=view_count_text,
                thumbnail_url=thumb_url,
            )
        )
        if len(results) >= max_results:
            break

    return results


def _search_youtube_fast(query: str, max_results: int) -> list[VideoResult]:
    try:
        api_resp = _SEARCH_SESSION.post(
            "https://www.youtube.com/youtubei/v1/search",
            json={
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20241201.00.00",
                        "hl": "en",
                        "gl": "US",
                    }
                },
                "query": query,
                "params": "EgIQAQ==",
            },
            timeout=(5, 10),
        )
        api_resp.raise_for_status()
        parsed = _parse_search_json(api_resp.json(), max_results)
        if parsed:
            return parsed
    except Exception:  # noqa: BLE001
        pass

    for params in ({"search_query": query, "sp": "EgIQAQ=="}, {"search_query": query}):
        try:
            resp = _SEARCH_SESSION.get(
                "https://www.youtube.com/results",
                params=params,
                timeout=(5, 10),
            )
            resp.raise_for_status()
            match = _INITIAL_DATA_RE.search(resp.text)
            if match:
                parsed = _parse_search_json(json.loads(match.group(1)), max_results)
                if parsed:
                    return parsed
        except Exception:  # noqa: BLE001
            pass

    return []


def search_youtube(query: str, max_results: int = 12) -> list[VideoResult]:
    """Search YouTube ultra-fast via cached session or inspect a direct URL via yt-dlp."""
    cleaned = query.strip()
    if not cleaned:
        return []

    cache_key = f"{max_results}:{cleaned.lower()}"
    now = time.monotonic()
    cached = _SEARCH_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _SEARCH_CACHE_TTL:
        return list(cached[1])

    direct_url = is_url(cleaned)
    emit_log("search", f"{'Resolving URL' if direct_url else 'Searching'}: {cleaned}")
    if not direct_url:
        try:
            fast_results = _search_youtube_fast(cleaned, max_results=max_results)
            if fast_results:
                if len(_SEARCH_CACHE) >= 20:
                    _SEARCH_CACHE.pop(next(iter(_SEARCH_CACHE)))
                _SEARCH_CACHE[cache_key] = (now, fast_results)
                return fast_results
        except Exception:  # noqa: BLE001
            pass

    yt_dlp = _get_yt_dlp()
    target = cleaned if direct_url else f"ytsearch{max_results}:{cleaned}"
    emit_log("yt-dlp", f"Extracting metadata: {target}")
    ydl_opts: dict = {
        "quiet": False,
        "noprogress": True,
        "no_warnings": False,
        "logger": _YtdlpLogger(),
        "extract_flat": False if direct_url else True,
        "skip_download": True,
        "noplaylist": True,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(target, download=False)

    if not info:
        return []

    entries = info.get("entries")
    if entries is not None:
        out = [_entry_to_result(item) for item in entries if item]
    else:
        out = [_entry_to_result(info)]

    if out:
        if len(_SEARCH_CACHE) >= 20:
            _SEARCH_CACHE.pop(next(iter(_SEARCH_CACHE)))
        _SEARCH_CACHE[cache_key] = (now, out)
    return out


def _format_speed(speed_bps: Optional[float]) -> str:
    if not speed_bps:
        return "--"
    if speed_bps >= 1_048_576:
        return f"{speed_bps / 1_048_576:.2f} MB/s"
    if speed_bps >= 1024:
        return f"{speed_bps / 1024:.1f} KB/s"
    return f"{speed_bps:.0f} B/s"


def _format_eta(eta_seconds: Optional[float | int]) -> str:
    if eta_seconds is None:
        return "--"
    return format_duration(eta_seconds)


def _build_format_selector(height: int, stream_mode: str, has_ffmpeg: bool) -> str:
    if stream_mode == "audio_only":
        return "ba/b" if has_ffmpeg else "ba[ext=m4a]/ba/b"

    if stream_mode == "video_only":
        return f"bv*[height<={height}][ext=mp4]/bv*[height<={height}]/b[height<={height}]"

    if has_ffmpeg:
        return (
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/b"
        )

    return f"b[height<={height}][ext=mp4]/b[height<={height}]/b"


def _trim_tag(start_sec: float, end_sec: float) -> str:
    s = format_duration(start_sec).replace(":", "m") + "s"
    e = format_duration(end_sec).replace(":", "m") + "s"
    return f" [trim {s}-{e}]"


def download_video(
    url: str,
    output_dir: str | Path,
    quality_label: str,
    stream_mode_label: str,
    on_progress: Callable[[DownloadProgress], None],
    is_cancelled: Callable[[], bool],
    trim_range: Optional[tuple[float, float]] = None,
) -> tuple[Path, Optional[Path]]:
    """Download a full or trimmed video/audio and return (output_dir, final_filepath)."""
    out_path = Path(output_dir).expanduser().resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    height = QUALITY_HEIGHTS.get(quality_label, 1080)
    stream_mode = STREAM_MODES.get(stream_mode_label, "video_audio")
    ffmpeg_dir = find_ffmpeg_location()

    if trim_range is not None:
        start_sec, end_sec = trim_range
        if end_sec <= start_sec:
            raise ValueError("Trim end time must be greater than start time.")
        if not ffmpeg_dir:
            raise RuntimeError(
                "FFmpeg is required to trim a section of media. "
                "Install FFmpeg or place ffmpeg.exe in the 'bin' folder."
            )

    last_file = ""
    final_filepath: Optional[Path] = None

    def progress_hook(data: dict) -> None:
        nonlocal last_file, final_filepath
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")

        status = str(data.get("status") or "")
        filename = str(data.get("filename") or "")
        if filename:
            last_file = Path(filename).name
            if status == "finished":
                candidate = Path(filename)
                if candidate.exists():
                    final_filepath = candidate

        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            percent = (downloaded / total * 100.0) if total > 0 else 0.0
            on_progress(
                DownloadProgress(
                    status="downloading",
                    percent=min(max(percent, 0.0), 100.0),
                    speed_text=_format_speed(data.get("speed")),
                    eta_text=_format_eta(data.get("eta")),
                    filename=last_file,
                )
            )
        elif status == "finished":
            on_progress(
                DownloadProgress(
                    status="processing",
                    percent=100.0,
                    speed_text="--",
                    eta_text="00:00",
                    filename=last_file,
                )
            )

    def postprocessor_hook(data: dict) -> None:
        nonlocal final_filepath
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")
        if data.get("status") == "finished":
            info = data.get("info_dict") or {}
            filepath = info.get("filepath") or data.get("filepath")
            if filepath and Path(filepath).exists():
                final_filepath = Path(filepath)
            name = Path(filepath).name if filepath else last_file
            on_progress(
                DownloadProgress(
                    status="completed",
                    percent=100.0,
                    speed_text="--",
                    eta_text="00:00",
                    filename=name,
                )
            )

    suffix = _trim_tag(*trim_range) if trim_range is not None else ""
    mode_tag = " [no-audio]" if stream_mode == "video_only" else ""
    outtmpl = str(out_path / f"%(title).110B [%(id)s]{mode_tag}{suffix}.%(ext)s")

    base_opts: dict = {
        "outtmpl": outtmpl,
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": False,
        "noprogress": True,
        "no_warnings": False,
        "logger": _YtdlpLogger(),
        "retries": 3,
        "fragment_retries": 5,
        "format": _build_format_selector(height, stream_mode, bool(ffmpeg_dir)),
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
    }

    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        base_opts["js_runtimes"] = js_runtimes
    base_opts["remote_components"] = {"ejs:github"}

    if ffmpeg_dir:
        current_path = os.environ.get("PATH", "")
        if ffmpeg_dir not in current_path.split(os.pathsep):
            os.environ["PATH"] = f"{ffmpeg_dir}{os.pathsep}{current_path}" if current_path else ffmpeg_dir
        base_opts["ffmpeg_location"] = ffmpeg_dir
        if stream_mode == "video_audio":
            base_opts["merge_output_format"] = "mp4"
        elif stream_mode == "audio_only":
            base_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]

    ext_ytdlp = get_external_ytdlp_exe()
    client_strategies: list[Optional[list[str]]] = [
        None,
        ["tv", "web_safari", "web"],
        ["android_vr", "ios", "mweb"],
    ]

    emit_log("yt-dlp", f"Starting download [{stream_mode_label} / {quality_label}]: {url}")

    if ext_ytdlp is not None:
        emit_log("yt-dlp", f"Using updated binary: {ext_ytdlp}")
        return _download_via_external_ytdlp(
            ext_ytdlp=ext_ytdlp,
            url=url,
            out_path=out_path,
            outtmpl=outtmpl,
            height=height,
            stream_mode=stream_mode,
            ffmpeg_dir=ffmpeg_dir,
            js_runtimes=js_runtimes,
            trim_range=trim_range,
            client_strategies=client_strategies,
            on_progress=on_progress,
            is_cancelled=is_cancelled,
        )

    yt_dlp = _get_yt_dlp()
    if trim_range is not None:
        from yt_dlp.utils import download_range_func  # noqa: PLC0415

        start_sec, end_sec = trim_range
        base_opts["download_ranges"] = download_range_func(None, [(start_sec, end_sec)])
        base_opts["force_keyframes_at_cuts"] = True

    last_error: Optional[Exception] = None
    for idx, clients in enumerate(client_strategies):
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")

        attempt_opts = dict(base_opts)
        if clients is not None:
            attempt_opts["extractor_args"] = {"youtube": {"player_client": clients}}

        try:
            with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                if idx > 0:
                    try:
                        ydl.cache.remove()
                    except Exception:  # noqa: BLE001
                        pass
                ydl.download([url])
            emit_log("yt-dlp", f"Download complete -> {final_filepath or out_path}")
            return out_path, final_filepath
        except DownloadCancelled:
            raise
        except yt_dlp.utils.DownloadError as exc:
            last_error = exc
            msg = str(exc)
            emit_log("ERROR", msg)
            is_403 = "403" in msg or "Forbidden" in msg
            if not is_403 or idx == len(client_strategies) - 1:
                raise
            # Remove partial files before retrying with a different YouTube client.
            for part_file in out_path.glob("*.part"):
                try:
                    part_file.unlink()
                except OSError:
                    pass

    if last_error is not None:
        raise last_error
    return out_path, final_filepath


_EXT_PROG_RE = re.compile(
    r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+\S+(?:\s+at\s+(\S+(?:/s)?))?(?:\s+ETA\s+(\S+))?"
)


def _download_via_external_ytdlp(
    ext_ytdlp: Path,
    url: str,
    out_path: Path,
    outtmpl: str,
    height: int,
    stream_mode: str,
    ffmpeg_dir: Optional[str],
    js_runtimes: dict[str, dict[str, str]],
    trim_range: Optional[tuple[float, float]],
    client_strategies: list[Optional[list[str]]],
    on_progress: Callable[[DownloadProgress], None],
    is_cancelled: Callable[[], bool],
) -> tuple[Path, Optional[Path]]:
    before_files = {p.resolve() for p in out_path.iterdir() if p.is_file()}
    fmt = _build_format_selector(height, stream_mode, bool(ffmpeg_dir))
    base_cmd = [
        str(ext_ytdlp),
        "-o", outtmpl,
        "--windows-filenames",
        "--no-playlist",
        "--newline",
        "--retries", "3",
        "--fragment-retries", "5",
        "-f", fmt,
        "--remote-components", "ejs:github",
    ]
    for runtime_name, runtime_cfg in js_runtimes.items():
        r_path = runtime_cfg.get("path")
        if r_path:
            base_cmd.extend(["--js-runtimes", f"{runtime_name}:{r_path}"])
    if ffmpeg_dir:
        base_cmd.extend(["--ffmpeg-location", ffmpeg_dir])
        if stream_mode == "video_audio":
            base_cmd.extend(["--merge-output-format", "mp4"])
        elif stream_mode == "audio_only":
            base_cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "192K"])
    if trim_range is not None:
        s_sec, e_sec = trim_range
        base_cmd.extend(["--download-sections", f"*{s_sec:.3f}-{e_sec:.3f}", "--force-keyframes-at-cuts"])

    last_error = "yt-dlp subprocess failed"
    for idx, clients in enumerate(client_strategies):
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")
        cmd = list(base_cmd)
        if clients is not None:
            cmd.extend(["--extractor-args", f"youtube:player_client={','.join(clients)}"])
        cmd.append(url)

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_create_no_window_flags(),
        )
        tail_lines: list[str] = []
        last_name = ""
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if is_cancelled():
                proc.terminate()
                raise DownloadCancelled("Download cancelled by user.")
            line = raw_line.strip()
            if not line:
                continue
            emit_log("yt-dlp", line)
            tail_lines.append(line)
            if len(tail_lines) > 20:
                tail_lines.pop(0)
            m = _EXT_PROG_RE.search(line)
            if m:
                pct = float(m.group(1))
                spd = m.group(2) or "--"
                eta = m.group(3) or "--"
                on_progress(
                    DownloadProgress(
                        status="downloading",
                        percent=min(max(pct, 0.0), 100.0),
                        speed_text=spd,
                        eta_text=eta,
                        filename=last_name or "Media",
                    )
                )
            elif "Destination:" in line:
                last_name = Path(line.split("Destination:", 1)[1].strip()).name
            elif "[Merger]" in line or "[ExtractAudio]" in line:
                on_progress(
                    DownloadProgress(
                        status="processing",
                        percent=100.0,
                        speed_text="--",
                        eta_text="00:00",
                        filename=last_name or "Media",
                    )
                )

        rc = proc.wait()
        if rc == 0:
            after_files = [
                p for p in out_path.iterdir()
                if p.is_file() and p.resolve() not in before_files and not p.name.endswith(".part")
            ]
            newest = max(after_files, key=lambda p: p.stat().st_mtime, default=None)
            on_progress(
                DownloadProgress(
                    status="completed",
                    percent=100.0,
                    speed_text="--",
                    eta_text="00:00",
                    filename=newest.name if newest else (last_name or "Media"),
                )
            )
            emit_log("yt-dlp", f"Download complete -> {newest or out_path}")
            return out_path, newest

        last_error = "\n".join(tail_lines[-5:]) or f"yt-dlp exited with code {rc}"
        is_403 = "403" in last_error or "Forbidden" in last_error
        if not is_403 or idx == len(client_strategies) - 1:
            raise RuntimeError(last_error)

    raise RuntimeError(last_error)

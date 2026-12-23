#!/usr/bin/env python3
"""YT Unlocked (Portable) — Cross-platform single-file YouTube search, trim & downloader.

Works on Windows, macOS, Linux, Raspberry Pi, and Android (Termux / Pydroid):
  - Uses built-in Tkinter dark GUI on desktop systems with a display.
  - Automatically falls back to interactive terminal mode on headless / Termux / SSH (or with --cli).

Copyright © SingedBeet || Oajdept Turbo
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Iterator, Optional
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


APP_NAME = "YT Unlocked (Portable Beta)"
COPYRIGHT_TEXT = "© SingedBeet || Oajdept Turbo"
BETA_NOTICE = (
    "BETA: This program is currently in beta and may occasionally experience bugs or glitches. "
    "Please report any issues on our GitHub page, and check your antivirus if anything is blocked."
)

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

_SEARCH_CACHE: dict[str, tuple[float, list["VideoResult"]]] = {}
_SEARCH_CACHE_TTL = 300.0
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_INITIAL_DATA_RE = re.compile(r"var ytInitialData\s*=\s*(\{.*?\});</script>")


class DownloadCancelled(Exception):
    """Raised when the user cancels a download."""


@dataclass(frozen=True)
class VideoResult:
    video_id: str
    title: str
    url: str
    channel: str
    duration_seconds: Optional[float]
    duration_text: str
    view_count_text: str


@dataclass(frozen=True)
class DownloadProgress:
    status: str
    percent: float
    speed_text: str
    eta_text: str
    filename: str


def is_url(text: str) -> bool:
    parsed = urlparse(text.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def format_duration(seconds: Optional[float | int]) -> str:
    if seconds is None:
        return "Live / Unknown"
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def parse_timestamp(value: str) -> float:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Timestamp cannot be empty.")
    if re.fullmatch(r"\d+(\.\d+)?", cleaned):
        return float(cleaned)
    parts = cleaned.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    raise ValueError(f"Invalid timestamp '{value}'. Use SS, MM:SS, or HH:MM:SS.")


def get_os_media_dir(kind: str) -> Path:
    """Resolve Videos/Movies or Music folder cleanly across Windows, macOS, Linux, and Termux."""
    is_music = kind.lower().strip() == "music"
    resolved: Optional[Path] = None

    if sys.platform == "win32":
        try:
            import ctypes
            import uuid

            guid = "{4BD8D571-6D19-48D3-BE97-422220080E43}" if is_music else "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"
            guid_buf = ctypes.create_string_buffer(uuid.UUID(guid).bytes_le)
            path_ptr = ctypes.c_wchar_p()
            hr = ctypes.windll.shell32.SHGetKnownFolderPath(guid_buf, 0, None, ctypes.byref(path_ptr))
            if hr == 0 and path_ptr.value:
                resolved = Path(path_ptr.value)
            if path_ptr.value:
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:  # noqa: BLE001
            resolved = None
    elif sys.platform == "darwin":
        resolved = Path.home() / ("Music" if is_music else "Movies")
    else:
        termux_dir = Path.home() / "storage" / ("music" if is_music else "movies")
        if termux_dir.exists():
            resolved = termux_dir

    if resolved is None:
        resolved = Path.home() / ("Music" if is_music else "Videos")

    try:
        resolved.mkdir(parents=True, exist_ok=True)
        return resolved
    except OSError:
        fallback = Path.cwd() / ("Music" if is_music else "Videos")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def default_dir_for_stream_mode(stream_mode_label: str) -> Path:
    mode = STREAM_MODES.get(stream_mode_label, "video_audio")
    return get_os_media_dir("music" if mode == "audio_only" else "videos")


def open_in_file_manager(folder_path: str | Path, file_path: Optional[str | Path] = None) -> None:
    folder = Path(folder_path)
    folder.mkdir(parents=True, exist_ok=True)
    target = Path(file_path).resolve() if file_path else None
    try:
        if sys.platform == "win32":
            if target and target.exists():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                os.startfile(str(folder))
        elif sys.platform == "darwin":
            if target and target.exists():
                subprocess.Popen(["open", "-R", str(target)])
            else:
                subprocess.Popen(["open", str(folder)])
        else:
            for opener in ("xdg-open", "termux-open", "gio"):
                exe = shutil.which(opener)
                if exe:
                    args = [exe, "open", str(folder)] if opener == "gio" else [exe, str(folder)]
                    subprocess.Popen(args)
                    return
    except OSError:
        pass


def _bin_dirs() -> list[Path]:
    here = Path(__file__).resolve().parent
    return [here / "bin", here]


def find_ffmpeg_location() -> Optional[str]:
    for folder in _bin_dirs():
        if (folder / "ffmpeg.exe").is_file() or (folder / "ffmpeg").is_file():
            return str(folder)
    sys_ff = shutil.which("ffmpeg")
    return str(Path(sys_ff).resolve().parent) if sys_ff else None


def detect_js_runtimes() -> dict[str, dict[str, str]]:
    runtimes: dict[str, dict[str, str]] = {}
    bins = _bin_dirs()

    for key, names, extra in (
        (
            "deno",
            ("deno.exe", "deno"),
            [
                shutil.which("deno"),
                str(Path.home() / ".deno" / "bin" / "deno.exe"),
                str(Path.home() / ".deno" / "bin" / "deno"),
            ],
        ),
        (
            "node",
            ("node.exe", "node"),
            [
                shutil.which("node"),
                r"C:\Program Files\nodejs\node.exe",
                r"C:\Program Files (x86)\nodejs\node.exe",
                "/opt/homebrew/bin/node",
                "/usr/local/bin/node",
            ],
        ),
        (
            "bun",
            ("bun.exe", "bun"),
            [
                shutil.which("bun"),
                str(Path.home() / ".bun" / "bin" / "bun.exe"),
                str(Path.home() / ".bun" / "bin" / "bun"),
            ],
        ),
        ("quickjs", ("qjs.exe", "qjs"), [shutil.which("qjs")]),
    ):
        for cand in [str(d / n) for d in bins for n in names] + extra:
            if cand and Path(cand).is_file():
                runtimes[key] = {"path": str(Path(cand).resolve())}
                break

    return runtimes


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
    seen: set[str] = set()
    for vr in _iter_video_renderers(data):
        vid = str(vr.get("videoId") or "")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        title = _runs_text(vr.get("title")) or "Untitled video"
        channel = (
            _runs_text(vr.get("ownerText"))
            or _runs_text(vr.get("longBylineText"))
            or _runs_text(vr.get("shortBylineText"))
            or "Unknown channel"
        )
        dur_raw = _runs_text(vr.get("lengthText")).strip()
        dur_sec: Optional[float] = None
        if dur_raw:
            try:
                dur_sec = parse_timestamp(dur_raw)
            except ValueError:
                dur_sec = None
        view_raw = (_runs_text(vr.get("shortViewCountText")) or _runs_text(vr.get("viewCountText"))).strip()
        if view_raw and "view" not in view_raw.lower() and "watching" not in view_raw.lower():
            view_raw = f"{view_raw} views"

        results.append(
            VideoResult(
                video_id=vid,
                title=title,
                url=f"https://www.youtube.com/watch?v={vid}",
                channel=channel,
                duration_seconds=dur_sec,
                duration_text=dur_raw or "Live / Unknown",
                view_count_text=view_raw,
            )
        )
        if len(results) >= max_results:
            break
    return results


_PORTABLE_HTTP_SESSION: Any = None


def _get_http_session() -> Any:
    global _PORTABLE_HTTP_SESSION
    if _PORTABLE_HTTP_SESSION is None:
        try:
            import requests  # noqa: PLC0415

            try:
                import urllib3.util.connection as uconn  # noqa: PLC0415

                uconn.allowed_gai_family = lambda: socket.AF_INET
            except Exception:  # noqa: BLE001
                pass
            sess = requests.Session()
            sess.headers.update({"User-Agent": _USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
            _PORTABLE_HTTP_SESSION = sess
        except ImportError:
            _PORTABLE_HTTP_SESSION = False
    return _PORTABLE_HTTP_SESSION if _PORTABLE_HTTP_SESSION else None


def _search_youtube_fast(query: str, max_results: int) -> list[VideoResult]:
    sess = _get_http_session()
    payload = json.dumps(
        {
            "context": {
                "client": {"clientName": "WEB", "clientVersion": "2.20241201.00.00", "hl": "en", "gl": "US"}
            },
            "query": query,
            "params": "EgIQAQ==",
        }
    ).encode("utf-8")

    try:
        if sess is not None:
            resp = sess.post(
                "https://www.youtube.com/youtubei/v1/search",
                data=payload,
                headers={"Content-Type": "application/json"},
                timeout=(5, 10),
            )
            resp.raise_for_status()
            data = resp.json()
        else:
            req = Request(
                "https://www.youtube.com/youtubei/v1/search",
                data=payload,
                headers={"User-Agent": _USER_AGENT, "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        parsed = _parse_search_json(data, max_results)
        if parsed:
            return parsed
    except Exception:  # noqa: BLE001
        pass

    for params in ({"search_query": query, "sp": "EgIQAQ=="}, {"search_query": query}):
        try:
            if sess is not None:
                resp = sess.get("https://www.youtube.com/results", params=params, timeout=(5, 10))
                resp.raise_for_status()
                html = resp.text
            else:
                req_html = Request(
                    f"https://www.youtube.com/results?{urlencode(params)}",
                    headers={"User-Agent": _USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
                )
                with urlopen(req_html, timeout=8) as resp:
                    html = resp.read().decode("utf-8", errors="replace")
            match = _INITIAL_DATA_RE.search(html)
            if match:
                parsed = _parse_search_json(json.loads(match.group(1)), max_results)
                if parsed:
                    return parsed
        except Exception:  # noqa: BLE001
            pass

    return []


def ensure_yt_dlp(interactive: bool = False) -> Any:
    try:
        import yt_dlp  # noqa: PLC0415

        return yt_dlp
    except ImportError as exc:
        if interactive:
            ans = input("yt-dlp is not installed. Install 'yt-dlp[default]' now? [Y/n]: ").strip().lower()
            if ans in {"", "y", "yes"}:
                subprocess.check_call([sys.executable, "-m", "pip", "install", "yt-dlp[default]"])
                import yt_dlp  # noqa: PLC0415

                return yt_dlp
        raise RuntimeError(
            "yt-dlp is required. Install it with:\n  python -m pip install \"yt-dlp[default]\""
        ) from exc


def search_youtube(query: str, max_results: int = 12) -> list[VideoResult]:
    cleaned = query.strip()
    if not cleaned:
        return []

    cache_key = f"{max_results}:{cleaned.lower()}"
    now = time.monotonic()
    cached = _SEARCH_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _SEARCH_CACHE_TTL:
        return list(cached[1])

    direct_url = is_url(cleaned)
    if not direct_url:
        try:
            fast = _search_youtube_fast(cleaned, max_results)
            if fast:
                _SEARCH_CACHE[cache_key] = (now, fast)
                return fast
        except Exception:  # noqa: BLE001
            pass

    yt_dlp = ensure_yt_dlp()
    target = cleaned if direct_url else f"ytsearch{max_results}:{cleaned}"
    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": not direct_url,
        "skip_download": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False)
    if not info:
        return []

    entries = info.get("entries")
    raw_list = [e for e in entries if e] if entries is not None else [info]
    out: list[VideoResult] = []
    for entry in raw_list:
        vid = str(entry.get("id") or "")
        url = str(entry.get("webpage_url") or entry.get("url") or f"https://www.youtube.com/watch?v={vid}")
        dur = float(entry["duration"]) if entry.get("duration") is not None else None
        out.append(
            VideoResult(
                video_id=vid,
                title=str(entry.get("title") or "Untitled video"),
                url=url,
                channel=str(entry.get("channel") or entry.get("uploader") or "Unknown channel"),
                duration_seconds=dur,
                duration_text=format_duration(dur),
                view_count_text="",
            )
        )
    if out:
        _SEARCH_CACHE[cache_key] = (now, out)
    return out


def _format_speed(bps: Optional[float]) -> str:
    if not bps:
        return "--"
    if bps >= 1_048_576:
        return f"{bps / 1_048_576:.2f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{bps:.0f} B/s"


def _build_format_selector(height: int, stream_mode: str, has_ffmpeg: bool) -> str:
    if stream_mode == "audio_only":
        return "ba/b" if has_ffmpeg else "ba[ext=m4a]/ba/b"
    if stream_mode == "video_only":
        return f"bv*[height<={height}][ext=mp4]/bv*[height<={height}]/b[height<={height}]"
    if has_ffmpeg:
        return (
            f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
            f"bv*[height<={height}]+ba/b[height<={height}]/b"
        )
    return f"b[height<={height}][ext=mp4]/b[height<={height}]/b"


def download_video(
    url: str,
    output_dir: str | Path,
    quality_label: str,
    stream_mode_label: str,
    on_progress: Callable[[DownloadProgress], None],
    is_cancelled: Callable[[], bool],
    trim_range: Optional[tuple[float, float]] = None,
) -> tuple[Path, Optional[Path]]:
    yt_dlp = ensure_yt_dlp()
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
            raise RuntimeError("FFmpeg is required for trimming. Install ffmpeg and retry.")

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
            if status == "finished" and Path(filename).exists():
                final_filepath = Path(filename)
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            dl = data.get("downloaded_bytes") or 0
            pct = (dl / total * 100.0) if total > 0 else 0.0
            on_progress(
                DownloadProgress(
                    status="downloading",
                    percent=min(max(pct, 0.0), 100.0),
                    speed_text=_format_speed(data.get("speed")),
                    eta_text=format_duration(data.get("eta")) if data.get("eta") is not None else "--",
                    filename=last_file,
                )
            )
        elif status == "finished":
            on_progress(DownloadProgress("processing", 100.0, "--", "00:00", last_file))

    def postprocessor_hook(data: dict) -> None:
        nonlocal final_filepath
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")
        if data.get("status") == "finished":
            info = data.get("info_dict") or {}
            fp = info.get("filepath") or data.get("filepath")
            if fp and Path(fp).exists():
                final_filepath = Path(fp)
            on_progress(DownloadProgress("completed", 100.0, "--", "00:00", Path(fp).name if fp else last_file))

    trim_tag = ""
    if trim_range is not None:
        s_tag = format_duration(trim_range[0]).replace(":", "m") + "s"
        e_tag = format_duration(trim_range[1]).replace(":", "m") + "s"
        trim_tag = f" [trim {s_tag}-{e_tag}]"
    mode_tag = " [no-audio]" if stream_mode == "video_only" else ""

    base_opts: dict[str, Any] = {
        "outtmpl": str(out_path / f"%(title).110B [%(id)s]{mode_tag}{trim_tag}.%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 5,
        "format": _build_format_selector(height, stream_mode, bool(ffmpeg_dir)),
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "remote_components": {"ejs:github"},
    }

    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        base_opts["js_runtimes"] = js_runtimes

    if ffmpeg_dir:
        cur_path = os.environ.get("PATH", "")
        if ffmpeg_dir not in cur_path.split(os.pathsep):
            os.environ["PATH"] = f"{ffmpeg_dir}{os.pathsep}{cur_path}" if cur_path else ffmpeg_dir
        base_opts["ffmpeg_location"] = ffmpeg_dir
        if stream_mode == "video_audio":
            base_opts["merge_output_format"] = "mp4"
        elif stream_mode == "audio_only":
            base_opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
            ]

    if trim_range is not None:
        from yt_dlp.utils import download_range_func  # noqa: PLC0415

        base_opts["download_ranges"] = download_range_func(None, [trim_range])
        base_opts["force_keyframes_at_cuts"] = True

    strategies: list[Optional[list[str]]] = [
        None,
        ["tv", "web_safari", "web"],
        ["android_vr", "ios", "mweb"],
    ]
    for idx, clients in enumerate(strategies):
        if is_cancelled():
            raise DownloadCancelled("Download cancelled by user.")
        opts = dict(base_opts)
        if clients is not None:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                if idx > 0:
                    try:
                        ydl.cache.remove()
                    except Exception:  # noqa: BLE001
                        pass
                ydl.download([url])
            return out_path, final_filepath
        except DownloadCancelled:
            raise
        except yt_dlp.utils.DownloadError as exc:
            msg = str(exc)
            if ("403" not in msg and "Forbidden" not in msg) or idx == len(strategies) - 1:
                raise
            for part in out_path.glob("*.part"):
                try:
                    part.unlink()
                except OSError:
                    pass

    return out_path, final_filepath


def run_tk_gui() -> None:
    """Built-in Tkinter dark GUI for Windows, macOS, and Linux desktops."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("1120x760")
    root.minsize(820, 600)
    root.configure(bg="#090C12")
    ico_path = Path(__file__).resolve().parent / "app.ico"
    if sys.platform == "win32" and ico_path.is_file():
        try:
            root.iconbitmap(str(ico_path))
        except tk.TclError:
            pass
    try:
        root.state("zoomed")
    except tk.TclError:
        try:
            root.attributes("-zoomed", True)
        except tk.TclError:
            pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TProgressbar", troughcolor="#161D2B", background="#EF4444", thickness=12)

    events: queue.Queue[tuple[str, Any]] = queue.Queue()
    results_data: list[VideoResult] = []
    selected_idx: list[Optional[int]] = [None]
    is_downloading = [False]
    search_gen = [0]
    cancel_evt = threading.Event()
    auto_dir = [True]

    mode_var = tk.StringVar(value="Video + Audio")
    quality_var = tk.StringVar(value="1080p")
    trim_var = tk.BooleanVar(value=False)
    start_var = tk.StringVar(value="00:00")
    end_var = tk.StringVar(value="01:00")
    dir_var = tk.StringVar(value=str(default_dir_for_stream_mode("Video + Audio")))

    # Header & Beta Banner
    hdr = tk.Frame(root, bg="#0E131D", highlightbackground="#252E40", highlightthickness=1)
    hdr.pack(fill="x", padx=14, pady=(12, 6))
    tk.Label(
        hdr, text="YT", bg="#EF4444", fg="#FFFFFF", font=("TkDefaultFont", 10, "bold"), padx=9, pady=4
    ).pack(side="left", padx=(10, 4), pady=8)
    tk.Label(
        hdr, text="UNLOCKED", bg="#0E131D", fg="#FBBF24", font=("TkDefaultFont", 11, "bold")
    ).pack(side="left", padx=(0, 8))
    tk.Label(
        hdr, text="Portable Any-Device Downloader", bg="#0E131D", fg="#94A3B8", font=("TkDefaultFont", 10)
    ).pack(side="left")
    ff_text = "FFmpeg: Ready" if find_ffmpeg_location() else "FFmpeg: Missing (Trim/MP3 limited)"
    ff_col = "#10B981" if find_ffmpeg_location() else "#F59E0B"
    tk.Label(hdr, text=ff_text, bg="#0E131D", fg=ff_col, font=("TkDefaultFont", 9, "bold")).pack(side="right", padx=12)

    beta = tk.Frame(root, bg="#191318", highlightbackground="#5B2B2B", highlightthickness=1)
    beta.pack(fill="x", padx=14, pady=(0, 8))
    tk.Label(beta, text=BETA_NOTICE, bg="#191318", fg="#FDE68A", font=("TkDefaultFont", 9), wraplength=1040, justify="left").pack(
        side="left", padx=10, pady=6
    )

    # Search row
    sframe = tk.Frame(root, bg="#111622", highlightbackground="#252E40", highlightthickness=1)
    sframe.pack(fill="x", padx=14, pady=(0, 10))
    search_entry = tk.Entry(
        sframe, bg="#090D15", fg="#F8FAFC", insertbackground="#F59E0B", relief="flat", font=("TkDefaultFont", 11)
    )
    search_entry.pack(side="left", fill="x", expand=True, padx=(12, 8), pady=10, ipady=6)

    def do_search(_event: Any = None) -> None:
        q = search_entry.get().strip()
        if not q:
            return
        search_gen[0] += 1
        gen = search_gen[0]
        search_btn.configure(text="Searching...")
        status_lbl.configure(text=f"Searching for '{q}'...")

        def worker() -> None:
            try:
                res = search_youtube(q, max_results=12)
                events.put(("search_ok", (gen, res)))
            except Exception as exc:  # noqa: BLE001
                events.put(("search_err", (gen, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    search_entry.bind("<Return>", do_search)
    search_btn = tk.Button(
        sframe, text="Search", command=do_search, bg="#EF4444", fg="#FFFFFF", activebackground="#DC2626", relief="flat", padx=18, pady=6, font=("TkDefaultFont", 10, "bold")
    )
    search_btn.pack(side="right", padx=(0, 12), pady=10)

    # Main Split
    body = tk.Frame(root, bg="#090C12")
    body.pack(fill="both", expand=True, padx=14, pady=(0, 8))

    left = tk.Frame(body, bg="#111622", highlightbackground="#252E40", highlightthickness=1)
    left.pack(side="left", fill="both", expand=True, padx=(0, 8))
    tk.Label(left, text="SEARCH RESULTS", bg="#111622", fg="#94A3B8", font=("TkDefaultFont", 9, "bold")).pack(
        anchor="w", padx=12, pady=(10, 4)
    )
    listbox = tk.Listbox(
        left,
        bg="#0B0F17",
        fg="#E2E8F0",
        selectbackground="#EF4444",
        selectforeground="#FFFFFF",
        relief="flat",
        font=("TkDefaultFont", 10),
        activestyle="none",
    )
    listbox.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    right = tk.Frame(body, bg="#111622", highlightbackground="#252E40", highlightthickness=1, width=370)
    right.pack(side="right", fill="y")
    right.pack_propagate(False)

    tk.Label(right, text="DOWNLOAD STUDIO", bg="#111622", fg="#94A3B8", font=("TkDefaultFont", 9, "bold")).pack(
        anchor="w", padx=14, pady=(12, 6)
    )
    sel_lbl = tk.Label(right, text="No video selected", bg="#0D121C", fg="#F8FAFC", wraplength=330, justify="left", padx=10, pady=8)
    sel_lbl.pack(fill="x", padx=12, pady=(0, 10))

    def on_mode_change(*_args: Any) -> None:
        if auto_dir[0]:
            dir_var.set(str(default_dir_for_stream_mode(mode_var.get())))
        q_menu.configure(state="disabled" if mode_var.get() == "Audio Only" else "normal")

    tk.Label(right, text="Stream Type", bg="#111622", fg="#CBD5E1", font=("TkDefaultFont", 9, "bold")).pack(anchor="w", padx=14)
    m_frame = tk.Frame(right, bg="#111622")
    m_frame.pack(fill="x", padx=12, pady=(4, 10))
    for m_name in STREAM_MODES:
        tk.Radiobutton(
            m_frame, text=m_name, variable=mode_var, value=m_name, command=on_mode_change,
            bg="#111622", fg="#E2E8F0", selectcolor="#EF4444", activebackground="#111622"
        ).pack(side="left", padx=4)

    tk.Label(right, text="Video Quality (720p - 4K)", bg="#111622", fg="#CBD5E1", font=("TkDefaultFont", 9, "bold")).pack(
        anchor="w", padx=14
    )
    q_menu = tk.OptionMenu(right, quality_var, *QUALITY_HEIGHTS.keys())
    q_menu.configure(bg="#161D2B", fg="#FBBF24", highlightthickness=0, relief="flat")
    q_menu.pack(fill="x", padx=14, pady=(4, 10))

    tk.Checkbutton(
        right, text="Trim Video Section (Start - End)", variable=trim_var,
        bg="#111622", fg="#CBD5E1", selectcolor="#F59E0B", activebackground="#111622"
    ).pack(anchor="w", padx=12, pady=(2, 4))

    t_frame = tk.Frame(right, bg="#0D121C", padx=8, pady=8)
    t_frame.pack(fill="x", padx=14, pady=(0, 10))
    tk.Label(t_frame, text="Start:", bg="#0D121C", fg="#94A3B8").grid(row=0, column=0, padx=4)
    tk.Entry(t_frame, textvariable=start_var, width=10, bg="#090D15", fg="#F8FAFC", relief="flat").grid(row=0, column=1, padx=4)
    tk.Label(t_frame, text="End:", bg="#0D121C", fg="#94A3B8").grid(row=0, column=2, padx=4)
    tk.Entry(t_frame, textvariable=end_var, width=10, bg="#090D15", fg="#F8FAFC", relief="flat").grid(row=0, column=3, padx=4)

    d_frame = tk.Frame(right, bg="#111622")
    d_frame.pack(fill="x", padx=14, pady=(0, 10))
    tk.Entry(d_frame, textvariable=dir_var, state="readonly", readonlybackground="#090D15", fg="#FBBF24", relief="flat").pack(
        side="left", fill="x", expand=True, ipady=4
    )

    def pick_dir() -> None:
        chosen = filedialog.askdirectory(initialdir=dir_var.get())
        if chosen:
            auto_dir[0] = False
            dir_var.set(chosen)

    tk.Button(d_frame, text="Folder", command=pick_dir, bg="#161D2B", fg="#CBD5E1", relief="flat").pack(side="right", padx=(6, 0))

    def on_select(_evt: Any = None) -> None:
        sel = listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        selected_idx[0] = idx
        v = results_data[idx]
        sel_lbl.configure(text=f"{v.title}\n{v.channel} • {v.duration_text}")
        start_var.set("00:00")
        end_var.set(v.duration_text if v.duration_seconds else "01:00")

    listbox.bind("<<ListboxSelect>>", on_select)

    def start_dl() -> None:
        if is_downloading[0] or selected_idx[0] is None:
            return
        v = results_data[selected_idx[0]]
        trim_range: Optional[tuple[float, float]] = None
        if trim_var.get():
            try:
                trim_range = (parse_timestamp(start_var.get()), parse_timestamp(end_var.get()))
            except ValueError as exc:
                messagebox.showerror("Invalid Trim", str(exc))
                return

        is_downloading[0] = True
        cancel_evt.clear()
        dl_btn.configure(state="disabled")
        cancel_btn.configure(state="normal")
        pbar["value"] = 0
        status_lbl.configure(text=f"Starting {quality_var.get()} ({mode_var.get()})...")

        def worker() -> None:
            try:
                out_dir, fp = download_video(
                    v.url,
                    dir_var.get(),
                    quality_var.get(),
                    mode_var.get(),
                    lambda p: events.put(("dl_prog", p)),
                    cancel_evt.is_set,
                    trim_range,
                )
                events.put(("dl_done", (v.title, str(out_dir), str(fp) if fp else "")))
            except DownloadCancelled:
                events.put(("dl_cancel", v.title))
            except Exception as exc:  # noqa: BLE001
                events.put(("dl_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    btn_row = tk.Frame(right, bg="#111622")
    btn_row.pack(fill="x", padx=14, pady=(4, 8))
    dl_btn = tk.Button(
        btn_row, text="Download", command=start_dl, bg="#EF4444", fg="#FFFFFF", activebackground="#DC2626", relief="flat", pady=8, font=("TkDefaultFont", 10, "bold")
    )
    dl_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
    cancel_btn = tk.Button(
        btn_row, text="Cancel", command=cancel_evt.set, state="disabled", bg="#36151C", fg="#FDA4AF", relief="flat", pady=8, padx=12
    )
    cancel_btn.pack(side="right")

    pbar = ttk.Progressbar(right, maximum=100)
    pbar.pack(fill="x", padx=14, pady=(2, 6))
    status_lbl = tk.Label(right, text="Ready.", bg="#111622", fg="#94A3B8", wraplength=330, justify="left")
    status_lbl.pack(fill="x", padx=14)

    tk.Label(root, text=COPYRIGHT_TEXT, bg="#090C12", fg="#64748B", font=("TkDefaultFont", 9, "bold")).pack(
        anchor="w", padx=16, pady=(0, 8)
    )

    def _warmup_bg() -> None:
        sess = _get_http_session()
        if sess is not None:
            try:
                sess.get("https://www.youtube.com/generate_204", timeout=4)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=_warmup_bg, daemon=True).start()

    def poll() -> None:
        try:
            while True:
                kind, payload = events.get_nowait()
                if kind == "search_ok":
                    gen, items = payload
                    if gen != search_gen[0]:
                        continue
                    search_btn.configure(text="Search")
                    results_data.clear()
                    results_data.extend(items)
                    listbox.delete(0, tk.END)
                    for i, item in enumerate(results_data, 1):
                        listbox.insert(tk.END, f"{i}. {item.title}  [{item.duration_text}] — {item.channel}")
                    if results_data:
                        listbox.selection_set(0)
                        on_select()
                    status_lbl.configure(text=f"Found {len(results_data)} video(s).")
                elif kind == "search_err":
                    gen, err = payload
                    if gen != search_gen[0]:
                        continue
                    search_btn.configure(text="Search")
                    status_lbl.configure(text="Search failed.")
                    messagebox.showerror("Search Error", str(err))
                elif kind == "dl_prog":
                    pbar["value"] = payload.percent
                    status_lbl.configure(text=f"{payload.status}: {payload.percent:.1f}% | {payload.speed_text} | ETA {payload.eta_text}")
                elif kind == "dl_done":
                    title, out_dir, fp = payload
                    is_downloading[0] = False
                    dl_btn.configure(state="normal")
                    cancel_btn.configure(state="disabled")
                    pbar["value"] = 100
                    status_lbl.configure(text=f"Saved '{title}' to {out_dir}")
                    open_in_file_manager(out_dir, fp or None)
                elif kind == "dl_cancel":
                    is_downloading[0] = False
                    dl_btn.configure(state="normal")
                    cancel_btn.configure(state="disabled")
                    pbar["value"] = 0
                    status_lbl.configure(text=f"Cancelled: {payload}")
                elif kind == "dl_err":
                    is_downloading[0] = False
                    dl_btn.configure(state="normal")
                    cancel_btn.configure(state="disabled")
                    pbar["value"] = 0
                    status_lbl.configure(text="Download failed.")
                    messagebox.showerror("Download Error", str(payload))
        except queue.Empty:
            pass
        finally:
            root.after(80, poll)

    root.after(80, poll)
    search_entry.focus_set()
    root.mainloop()


def run_cli() -> None:
    """Interactive terminal mode for Android (Termux), SSH, Raspberry Pi, and headless OSes."""
    print(f"\n=== {APP_NAME} ===")
    print(BETA_NOTICE)
    print(f"{COPYRIGHT_TEXT}\n")
    ensure_yt_dlp(interactive=True)

    while True:
        query = input("Search YouTube (or paste URL, 'q' to quit): ").strip()
        if not query or query.lower() in {"q", "quit", "exit"}:
            break

        print("Searching...")
        results = search_youtube(query, max_results=10)
        if not results:
            print("No results found.\n")
            continue

        for idx, v in enumerate(results, 1):
            print(f"  [{idx}] {v.title} ({v.duration_text}) - {v.channel}")

        pick = input(f"Select video [1-{len(results)}] (or Enter to cancel): ").strip()
        if not pick.isdigit() or not (1 <= int(pick) <= len(results)):
            continue
        chosen = results[int(pick) - 1]

        print("Stream Type: [1] Video + Audio   [2] Video Only   [3] Audio Only (MP3)")
        m_pick = input("Choose [1-3] (default 1): ").strip()
        mode_map = {"1": "Video + Audio", "2": "Video Only", "3": "Audio Only", "": "Video + Audio"}
        mode_label = mode_map.get(m_pick, "Video + Audio")

        quality_label = "1080p"
        if mode_label != "Audio Only":
            print("Quality: [1] 720p   [2] 1080p   [3] 2K (1440p)   [4] 4K (2160p)")
            q_pick = input("Choose [1-4] (default 2): ").strip()
            q_map = {"1": "720p", "2": "1080p", "3": "2K (1440p)", "4": "4K (2160p)", "": "1080p"}
            quality_label = q_map.get(q_pick, "1080p")

        trim_range: Optional[tuple[float, float]] = None
        if input("Trim a section? [y/N]: ").strip().lower() in {"y", "yes"}:
            s_txt = input("  Start (SS or MM:SS): ").strip()
            e_txt = input("  End   (SS or MM:SS): ").strip()
            trim_range = (parse_timestamp(s_txt), parse_timestamp(e_txt))

        dest = default_dir_for_stream_mode(mode_label)
        print(f"Downloading to: {dest}")

        def show_prog(p: DownloadProgress) -> None:
            sys.stdout.write(f"\r  {p.status}: {p.percent:5.1f}% | {p.speed_text} | ETA {p.eta_text}   ")
            sys.stdout.flush()

        saved_dir, fp = download_video(
            chosen.url, dest, quality_label, mode_label, show_prog, lambda: False, trim_range
        )
        print(f"\nDone! Saved in {fp or saved_dir}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--cli", action="store_true", help="Run in interactive terminal mode.")
    parser.add_argument("--tk", action="store_true", help="Force built-in Tkinter GUI.")
    args = parser.parse_args()

    if args.cli:
        run_cli()
        return

    if not args.tk:
        try:
            import PySide6  # noqa: F401, PLC0415

            here = Path(__file__).resolve().parent
            if (here / "app.py").is_file() and (here / "downloader.py").is_file():
                sys.path.insert(0, str(here))
                import app as studio_app  # noqa: PLC0415

                studio_app.main()
                return
        except ImportError:
            pass

    try:
        import tkinter  # noqa: F401, PLC0415

        run_tk_gui()
    except Exception:  # noqa: BLE001
        run_cli()


if __name__ == "__main__":
    main()

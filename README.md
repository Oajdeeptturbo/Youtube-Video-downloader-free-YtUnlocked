# YT Unlocked

> **Solo Beta Notice:** YT Unlocked is an independent solo developer project and is currently in beta, so occasional bugs or YouTube extractor hiccups may occur. Please report any bugs or issues in [GitHub Issues](https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked/issues).

**YT Unlocked** is a free, open-source, **100% native** YouTube search, clip-trimming, and video/audio downloader for **Windows** and **Android** powered by `yt-dlp` and `FFmpeg` — with **no ads, no tracking, and no web wrappers**.

---

## Downloads (Releases)

Grab the ready-to-run binaries from the **[Latest Release](https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked/releases/latest)**:

| Platform | File | Notes |
| --- | --- | --- |
| **Windows (64-bit)** | `YT Unlocked.exe` | Standalone single-file Nuitka executable with built-in FFmpeg (`ffmpeg.exe`, `ffprobe.exe`, `node.exe`). Runs with zero setup. |
| **Android (8.0+ / API 26+)** | `YT Unlocked.apk` | Native Jetpack Compose APK (`arm64-v8a`, `armeabi-v7a`, `x86_64`) with embedded `youtubedl-android` + `FFmpeg`. |
| **Chrome / Edge Extension** | `YT-Unlocked-Extension.zip` | Zero-OS-install MV3 browser extension with bundled FFmpeg WASM (`720p–4K`, MP3, Trim) + `oajdeeptturbo.github.io` bridge. |
| **Portable Python (Any OS)** | `YT_Unlocked_Portable.py` | Single-file portable script (`tkinter` GUI + CLI fallback) for Windows, macOS, Linux, or Termux. |

> **Antivirus Note (Windows):** Because `YT Unlocked.exe` is compiled with Nuitka as a self-contained single-file binary and downloads online media via `yt-dlp`, Windows SmartScreen or third-party antivirus software may flag unknown publishers until verified. If blocked, allow/whitelist the executable in your security settings or inspect and build directly from source below.

---

## Features

### Windows Desktop Edition (`YT Unlocked.exe`)
- **Native YouTube Search & URL Resolver:** Fast IPv4-preferred YouTube search with `yt-dlp` fallback and live thumbnail previews.
- **Stream Modes:** **Video + Audio** (MP4), **Video Only** (mute stream), or **Audio Only** (192 kbps MP3).
- **Quality Selection (720p – 4K):** `720p`, `1080p`, `2K (1440p)`, and `4K (2160p)` with built-in `FFmpeg` merging.
- **Interactive Clip Trimmer:** Dual-handle timeline slider + timestamp inputs (`MM:SS` / `HH:MM:SS`) to cut and download exact sections.
- **Smart OS Folders:** Automatically saves videos to your Windows **Videos** folder and Audio Only MP3s to **Music**, opening Explorer directly on completion.
- **App Options & Hidden Live Terminal:** Console window stays hidden by default; open **Options** to toggle the in-app **Live Terminal**, switch `yt-dlp` channels (**Stable** / **Nightly**), or update `yt-dlp` & `FFmpeg` with your explicit permission.
- **HTTP 403 Multi-Client Fallback:** Automatically retries across YouTube player clients (`tv`, `web_safari`, `android_vr`, `ios`, `mweb`) if an extraction 403 occurs.

### Android App (`YT Unlocked.apk`)
- **YouTube Share Sheet Integration:** Tap **Share → YT Unlocked** inside the YouTube app to open the download studio or queue links directly.
- **Local `To Download` Collection:** Save videos natively on-device, import playlists, and tap **Download All** with persistent SQLite status tracking.
- **`Downloaded` Library & Notifications:** Displays saved media size/path (`Movies/YT Unlocked` & `Music/YT Unlocked`) with one-tap **Play / Open**, **Share**, progress notifications, and completion alerts.
- **Hidden-by-Default Terminal & Options Sheet:** Toggle **Show Live Terminal** inside **Options**, inspect installed `yt-dlp` & `FFmpeg` versions, clear cache/temp staging cleanly, or check for updates (**Stable** / **Nightly**).
- **User-Permissioned Updates & Cache Self-Healing:** Auto-checks for newer `yt-dlp` updates on startup and asks your permission before downloading; automatically sanitizes stale `cacheDir`/`codeCacheDir` across APK installs to prevent cache lock/crash errors.

---

## Building from Source

### Windows (`build_exe.ps1`)
Requires Python 3.11+ and `ffmpeg.exe` in `bin/`:
```powershell
pip install -r requirements.txt
.\build_exe.ps1
```
Or run directly from source:
```powershell
python app.py
```

### Android (`android/`)
Built with Kotlin 2.0, Jetpack Compose (BOM `2024.10.01`), `compileSdk 35`, `minSdk 26`, and `io.github.junkfood02.youtubedl-android:0.18.1`:
```bash
cd android
gradle assembleDebug
```

---

## Copyright & Credits
- **Author:** `© SingedBeet || Oajdept Turbo`
- Powered by open-source [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/), [PySide6](https://doc.qt.io/qtforpython-6/), and [youtubedl-android](https://github.com/junkfood02/youtubedl-android).

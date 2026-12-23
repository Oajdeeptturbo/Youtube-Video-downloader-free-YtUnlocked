$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "Checking Python..."
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    throw "Python was not found on PATH. Install Python 3.11+ first (e.g. winget install Python.Python.3.12)."
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv .venv
}

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$VenvPip = Join-Path $ProjectRoot ".venv\Scripts\pip.exe"

Write-Host "Installing dependencies..."
& $VenvPython -m pip install --upgrade pip
& $VenvPip install -r requirements.txt

$BinDir = Join-Path $ProjectRoot "bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$FfmpegLocal = Join-Path $BinDir "ffmpeg.exe"
$FfprobeLocal = Join-Path $BinDir "ffprobe.exe"
$NodeLocal = Join-Path $BinDir "node.exe"

if (-not (Test-Path $FfmpegLocal)) {
    $SystemFfmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($SystemFfmpeg) {
        Copy-Item $SystemFfmpeg.Source $FfmpegLocal -Force
        Write-Host "Copied ffmpeg.exe from $($SystemFfmpeg.Source)"
    }
}

if (-not (Test-Path $FfprobeLocal)) {
    $SystemFfprobe = Get-Command ffprobe -ErrorAction SilentlyContinue
    if ($SystemFfprobe) {
        Copy-Item $SystemFfprobe.Source $FfprobeLocal -Force
        Write-Host "Copied ffprobe.exe from $($SystemFfprobe.Source)"
    }
}

if (-not (Test-Path $NodeLocal)) {
    $SystemNode = Get-Command node -ErrorAction SilentlyContinue
    if ($SystemNode) {
        Copy-Item $SystemNode.Source $NodeLocal -Force
        Write-Host "Copied node.exe from $($SystemNode.Source)"
    }
}

$IconPath = Join-Path $ProjectRoot "app.ico"
$NuitkaOut = Join-Path $ProjectRoot "nuitka_dist"
$DistDir = Join-Path $ProjectRoot "dist"
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

$NuitkaArgs = @(
    "-m", "nuitka",
    "--onefile",
    "--onefile-cache-mode=cached",
    "--onefile-tempdir-spec={CACHE_DIR}/YTUnlocked/1.0.4",
    "--mingw64",
    "--assume-yes-for-downloads",
    "--jobs=2",
    "--enable-plugin=pyside6",
    "--include-package=yt_dlp",
    "--nofollow-import-to=yt_dlp.extractor.lazy_extractors",
    "--include-package=yt_dlp_ejs",
    "--include-package-data=yt_dlp_ejs",
    "--include-package=certifi",
    "--include-package-data=certifi",
    "--nofollow-import-to=PySide6.QtWebEngineCore,PySide6.QtWebEngineWidgets,PySide6.QtWebEngineQuick,PySide6.QtQml,PySide6.QtQuick",
    "--windows-console-mode=disable",
    "--product-name=YT Unlocked",
    "--company-name=SingedBeet || Oajdept Turbo",
    "--copyright=© SingedBeet || Oajdept Turbo",
    "--file-version=1.0.4.0",
    "--product-version=1.0.4.0",
    "--output-dir=$NuitkaOut",
    "--output-filename=YT Unlocked.exe"
)

if (Test-Path $IconPath) {
    $NuitkaArgs += "--windows-icon-from-ico=$IconPath"
    $NuitkaArgs += "--include-data-files=$IconPath=app.ico"
}

if (Test-Path $FfmpegLocal) {
    $NuitkaArgs += "--include-data-files=$FfmpegLocal=bin/ffmpeg.exe"
} else {
    Write-Warning "bin\ffmpeg.exe not found. 1080p-4K merging and video trimming require FFmpeg."
}

if (Test-Path $FfprobeLocal) {
    $NuitkaArgs += "--include-data-files=$FfprobeLocal=bin/ffprobe.exe"
}

if (Test-Path $NodeLocal) {
    $NuitkaArgs += "--include-data-files=$NodeLocal=bin/node.exe"
}

$NuitkaArgs += "app.py"

Write-Host "Building single-file YT Unlocked.exe with Nuitka..."
& $VenvPython @NuitkaArgs

Copy-Item (Join-Path $NuitkaOut "YT Unlocked.exe") (Join-Path $DistDir "YT Unlocked.exe") -Force

Write-Host "Done! Standalone single executable:"
Write-Host (Join-Path $DistDir "YT Unlocked.exe")

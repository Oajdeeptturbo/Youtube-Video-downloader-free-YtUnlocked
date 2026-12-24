let ffmpegCorePromise = null;
let currentAbortController = null;
let activeJobId = null;

function sendLog(tag, message) {
  chrome.runtime.sendMessage({ type: "OFFSCREEN_LOG", tag, message }).catch(() => {});
}

function sendProgress(jobId, fraction, metricsText, detailText) {
  chrome.runtime
    .sendMessage({
      type: "OFFSCREEN_PROGRESS",
      jobId,
      fraction,
      metricsText,
      detailText,
    })
    .catch(() => {});
}

async function getFFmpegCore() {
  if (!ffmpegCorePromise) {
    ffmpegCorePromise = window
      .createFFmpegCore({
        locateFile: (file) => chrome.runtime.getURL(`vendor/ffmpeg/${file}`),
      })
      .then((core) => {
        core.setLogger(({ type, message }) => {
          if (message && !message.startsWith("frame=")) {
            sendLog(type === "stderr" ? "ffmpeg" : "ffmpeg", message);
          }
        });
        return core;
      });
  }
  return ffmpegCorePromise;
}

function formatBytes(bytes) {
  if (!bytes) return "0 MB";
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${(bytes / 1024).toFixed(0)} KB`;
}

async function fetchStreamBuffer(url, totalBytes, label, jobId, progressStart, progressSpan, signal) {
  const CHUNK_SIZE = 6 * 1024 * 1024;
  if (!totalBytes || totalBytes <= CHUNK_SIZE) {
    const resp = await fetch(url, { signal });
    if (!resp.ok) throw new Error(`${label} HTTP ${resp.status}`);
    const reader = resp.body.getReader();
    const chunks = [];
    let received = 0;
    const expected = Number(resp.headers.get("content-length") || totalBytes || 0);
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      received += value.byteLength;
      const frac = expected > 0 ? Math.min(1, received / expected) : 0.5;
      const overall = progressStart + frac * progressSpan;
      sendProgress(
        jobId,
        overall,
        `${Math.round(overall * 100)}% • ${formatBytes(received)}${expected ? ` / ${formatBytes(expected)}` : ""}`,
        `Downloading ${label} (${formatBytes(received)})...`
      );
    }
    const merged = new Uint8Array(received);
    let offset = 0;
    for (const c of chunks) {
      merged.set(c, offset);
      offset += c.byteLength;
    }
    return merged;
  }

  // Range-chunked download keeps YouTube fast and unthrottled in browser fetch()
  const out = new Uint8Array(totalBytes);
  let pos = 0;
  while (pos < totalBytes) {
    if (signal.aborted) throw new Error("Cancelled");
    const end = Math.min(totalBytes - 1, pos + CHUNK_SIZE - 1);
    const sep = url.includes("?") ? "&" : "?";
    const chunkUrl = `${url}${sep}range=${pos}-${end}`;
    const resp = await fetch(chunkUrl, { signal });
    if (!resp.ok) throw new Error(`${label} chunk HTTP ${resp.status}`);
    const buf = new Uint8Array(await resp.arrayBuffer());
    out.set(buf, pos);
    pos += buf.byteLength;
    if (buf.byteLength === 0) break;
    const frac = Math.min(1, pos / totalBytes);
    const overall = progressStart + frac * progressSpan;
    sendProgress(
      jobId,
      overall,
      `${Math.round(overall * 100)}% • ${formatBytes(pos)} / ${formatBytes(totalBytes)}`,
      `Downloading ${label} (${formatBytes(pos)} / ${formatBytes(totalBytes)})...`
    );
  }
  return pos === totalBytes ? out : out.subarray(0, pos);
}

async function runJob(msg) {
  const {
    jobId,
    title,
    thumbnailUrl,
    filename,
    mode,
    ext,
    alreadyMuxed,
    videoUrl,
    videoBytes,
    audioUrl,
    audioBytes,
    trimStartSec,
    trimEndSec,
  } = msg;

  activeJobId = jobId;
  currentAbortController = new AbortController();
  const { signal } = currentAbortController;
  const hasTrim = trimStartSec != null && trimEndSec != null && trimEndSec > trimStartSec;

  try {
    let vBuf = null;
    let aBuf = null;

    if (videoUrl && audioUrl) {
      vBuf = await fetchStreamBuffer(videoUrl, videoBytes, "video stream", jobId, 0.04, 0.56, signal);
      aBuf = await fetchStreamBuffer(audioUrl, audioBytes, "audio stream", jobId, 0.60, 0.22, signal);
    } else if (videoUrl) {
      vBuf = await fetchStreamBuffer(videoUrl, videoBytes, "video stream", jobId, 0.04, 0.78, signal);
    } else if (audioUrl) {
      aBuf = await fetchStreamBuffer(audioUrl, audioBytes, "audio stream", jobId, 0.04, 0.78, signal);
    } else {
      throw new Error("No media stream URL provided.");
    }

    if (signal.aborted) throw new Error("Cancelled");

    let finalBytes;
    let mimeType = ext === "mp3" ? "audio/mpeg" : ext === "webm" ? "video/webm" : "video/mp4";

    // Fast path: full Video Only or already-muxed stream with no trim needs zero WASM pass
    if (!hasTrim && ((mode === "video_only" && vBuf) || alreadyMuxed)) {
      finalBytes = vBuf;
      sendProgress(jobId, 0.96, "96% • Finalizing", "Preparing file for browser download...");
    } else {
      sendProgress(
        jobId,
        0.84,
        "84% • FFmpeg WASM",
        mode === "audio_only"
          ? "Converting audio to 192 kbps MP3 with FFmpeg WASM..."
          : hasTrim
            ? "Trimming & processing clip with FFmpeg WASM..."
            : "Merging HD video + audio with FFmpeg WASM..."
      );
      const core = await getFFmpegCore();
      const inVideo = `in_v_${jobId}.${ext === "webm" ? "webm" : "mp4"}`;
      const inAudio = `in_a_${jobId}.${ext === "webm" ? "webm" : "m4a"}`;
      const outName = `out_${jobId}.${ext}`;

      const cleanupNames = [outName];
      const args = ["-y"];
      if (vBuf) {
        core.FS.writeFile(inVideo, vBuf);
        cleanupNames.push(inVideo);
        if (hasTrim) args.push("-ss", String(trimStartSec), "-to", String(trimEndSec));
        args.push("-i", inVideo);
      }
      if (aBuf) {
        core.FS.writeFile(inAudio, aBuf);
        cleanupNames.push(inAudio);
        if (hasTrim) args.push("-ss", String(trimStartSec), "-to", String(trimEndSec));
        args.push("-i", inAudio);
      }

      if (mode === "audio_only") {
        args.push("-vn", "-c:a", "libmp3lame", "-b:a", "192k", outName);
        mimeType = "audio/mpeg";
      } else if (mode === "video_only") {
        args.push("-an", "-c:v", "copy");
        if (ext === "mp4") args.push("-movflags", "+faststart");
        args.push(outName);
      } else {
        args.push("-c:v", "copy", "-c:a", "copy", "-shortest");
        if (ext === "mp4") args.push("-movflags", "+faststart");
        args.push(outName);
      }

      sendLog("ffmpeg", `Running: ffmpeg ${args.join(" ")}`);
      const rc = core.exec(...args);
      if (rc !== 0) {
        for (const n of cleanupNames) {
          try { core.FS.unlink(n); } catch {}
        }
        throw new Error(`FFmpeg WASM exited with code ${rc}`);
      }
      finalBytes = new Uint8Array(core.FS.readFile(outName));
      for (const n of cleanupNames) {
        try { core.FS.unlink(n); } catch {}
      }
    }

    sendProgress(jobId, 0.98, "98% • Saving", "Handing file off to browser Downloads...");
    const blob = new Blob([finalBytes], { type: mimeType });
    const blobUrl = URL.createObjectURL(blob);

    chrome.runtime.sendMessage({
      type: "OFFSCREEN_DONE",
      jobId,
      title,
      thumbnailUrl,
      filename,
      mode,
      blobUrl,
      sizeBytes: finalBytes.byteLength,
    });
  } catch (err) {
    if (!signal.aborted && err?.name !== "AbortError") {
      chrome.runtime.sendMessage({
        type: "OFFSCREEN_ERROR",
        jobId,
        error: err?.message || String(err),
        rawPayload: msg.rawPayload || null,
      });
    }
  } finally {
    if (activeJobId === jobId) {
      activeJobId = null;
      currentAbortController = null;
    }
  }
}

chrome.runtime.onMessage.addListener((msg) => {
  if (!msg || msg.target !== "offscreen") return;
  if (msg.type === "PROCESS_DOWNLOAD") {
    runJob(msg);
  } else if (msg.type === "CANCEL_JOB") {
    if (currentAbortController) currentAbortController.abort();
    activeJobId = null;
  } else if (msg.type === "REVOKE_BLOB" && msg.blobUrl) {
    try {
      URL.revokeObjectURL(msg.blobUrl);
    } catch {}
  }
});

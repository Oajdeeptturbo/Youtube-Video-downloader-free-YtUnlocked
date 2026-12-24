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
        core.setLogger(({ message }) => {
          if (message && !message.startsWith("frame=")) {
            sendLog("ffmpeg", message);
          }
        });
        return core;
      })
      .catch((err) => {
        ffmpegCorePromise = null;
        throw err;
      });
  }
  return ffmpegCorePromise;
}

function formatBytes(bytes) {
  if (!bytes) return "0 MB";
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${(bytes / 1024).toFixed(0)} KB`;
}

function concatUint8Arrays(chunks) {
  let total = 0;
  for (const c of chunks) total += c.byteLength;
  const out = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.byteLength;
  }
  return out;
}

function parseHlsMediaPlaylist(text) {
  const lines = String(text || "").split(/\r?\n/);
  let initUrl = null;
  const segments = [];
  let cursor = 0;
  let pendingDur = 4;

  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("#EXT-X-MAP:")) {
      const m = line.match(/URI="([^"]+)"/);
      if (m) initUrl = m[1];
    } else if (line.startsWith("#EXTINF:")) {
      const d = parseFloat(line.slice("#EXTINF:".length).split(",")[0]);
      if (!Number.isNaN(d) && d > 0) pendingDur = d;
    } else if (!line.startsWith("#") && /^https?:\/\//i.test(line)) {
      segments.push({
        url: line,
        duration: pendingDur,
        startSec: cursor,
        endSec: cursor + pendingDur,
      });
      cursor += pendingDur;
    }
  }
  return { initUrl, segments, totalDuration: cursor };
}

async function fetchWithRetry(url, signal, label) {
  let lastErr;
  for (let attempt = 0; attempt < 3; attempt++) {
    if (signal.aborted) throw new Error("Cancelled");
    try {
      const resp = await fetch(url, { credentials: "omit", signal });
      if (!resp.ok) {
        const err = new Error(`${label} HTTP ${resp.status}`);
        err.httpStatus = resp.status;
        if (resp.status === 403 || resp.status === 404 || resp.status === 410) throw err;
        lastErr = err;
      } else {
        return new Uint8Array(await resp.arrayBuffer());
      }
    } catch (e) {
      if (signal.aborted || e?.name === "AbortError") throw new Error("Cancelled");
      lastErr = e;
      if (e?.httpStatus === 403 || e?.httpStatus === 404 || e?.httpStatus === 410) throw e;
    }
    await new Promise((r) => setTimeout(r, 350 * (attempt + 1)));
  }
  throw lastErr || new Error(`${label} failed`);
}

async function fetchHlsStream(
  playlistUrl,
  label,
  jobId,
  progressStart,
  progressSpan,
  trimStartSec,
  trimEndSec,
  signal
) {
  sendProgress(jobId, progressStart, `${Math.round(progressStart * 100)}% • Playlist`, `Loading ${label} HLS playlist...`);
  const plResp = await fetch(playlistUrl, { credentials: "omit", signal });
  if (!plResp.ok) throw new Error(`${label} playlist HTTP ${plResp.status}`);
  const parsed = parseHlsMediaPlaylist(await plResp.text());
  if (!parsed.segments.length) throw new Error(`${label} HLS playlist had 0 segments.`);

  const hasTrim = trimStartSec != null && trimEndSec != null && trimEndSec > trimStartSec;
  let chosenSegs = parsed.segments;
  if (hasTrim) {
    const winStart = Math.max(0, trimStartSec - 2);
    const winEnd = trimEndSec + 1;
    const sliced = parsed.segments.filter((s) => s.endSec > winStart && s.startSec < winEnd);
    if (sliced.length > 0) chosenSegs = sliced;
  }

  const sliceStartSec = chosenSegs[0]?.startSec || 0;
  const tasks = [];
  if (parsed.initUrl) tasks.push(parsed.initUrl);
  for (const s of chosenSegs) tasks.push(s.url);

  const results = new Array(tasks.length);
  let nextIdx = 0;
  let completed = 0;
  let downloadedBytes = 0;
  const CONCURRENCY = 4;

  async function worker() {
    while (true) {
      if (signal.aborted) throw new Error("Cancelled");
      const i = nextIdx++;
      if (i >= tasks.length) return;
      const buf = await fetchWithRetry(tasks[i], signal, `${label} segment`);
      results[i] = buf;
      completed++;
      downloadedBytes += buf.byteLength;
      const frac = completed / tasks.length;
      const overall = progressStart + frac * progressSpan;
      sendProgress(
        jobId,
        overall,
        `${Math.round(overall * 100)}% • ${completed}/${tasks.length} • ${formatBytes(downloadedBytes)}`,
        `Downloading ${label} (${completed}/${tasks.length} parts, ${formatBytes(downloadedBytes)})...`
      );
    }
  }

  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, tasks.length) }, () => worker()));
  return {
    bytes: concatUint8Arrays(results),
    isMp4Container: Boolean(parsed.initUrl),
    sliceStartSec,
  };
}

async function fetchStreamBuffer(url, totalBytes, label, jobId, progressStart, progressSpan, signal) {
  const CHUNK_SIZE = 6 * 1024 * 1024;
  if (!totalBytes || totalBytes <= CHUNK_SIZE) {
    const resp = await fetch(url, { credentials: "omit", signal });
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
    return concatUint8Arrays(chunks);
  }

  // Range-chunked progressive fallback
  const out = new Uint8Array(totalBytes);
  let pos = 0;
  while (pos < totalBytes) {
    if (signal.aborted) throw new Error("Cancelled");
    const end = Math.min(totalBytes - 1, pos + CHUNK_SIZE - 1);
    const sep = url.includes("?") ? "&" : "?";
    const chunkUrl = `${url}${sep}range=${pos}-${end}`;
    const resp = await fetch(chunkUrl, { credentials: "omit", signal });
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
    isHls,
    hlsVideoUrl,
    hlsAudioUrl,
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

  const cleanupNames = [];
  let core = null;

  try {
    let vBuf = null;
    let aBuf = null;
    let vExt = ext === "webm" ? "webm" : "mp4";
    let aExt = ext === "webm" ? "webm" : "m4a";
    let vOffset = 0;
    let aOffset = 0;
    let aIsTs = false;

    if (isHls) {
      if (hlsVideoUrl && hlsAudioUrl) {
        const vRes = await fetchHlsStream(hlsVideoUrl, "video", jobId, 0.04, 0.56, trimStartSec, trimEndSec, signal);
        const aRes = await fetchHlsStream(hlsAudioUrl, "audio", jobId, 0.60, 0.22, trimStartSec, trimEndSec, signal);
        vBuf = vRes.bytes;
        aBuf = aRes.bytes;
        vExt = vRes.isMp4Container ? "mp4" : "ts";
        aExt = aRes.isMp4Container ? "mp4" : "ts";
        aIsTs = !aRes.isMp4Container;
        vOffset = vRes.sliceStartSec;
        aOffset = aRes.sliceStartSec;
      } else if (hlsVideoUrl) {
        const vRes = await fetchHlsStream(hlsVideoUrl, "video", jobId, 0.04, 0.78, trimStartSec, trimEndSec, signal);
        vBuf = vRes.bytes;
        vExt = vRes.isMp4Container ? "mp4" : "ts";
        vOffset = vRes.sliceStartSec;
      } else if (hlsAudioUrl) {
        const aRes = await fetchHlsStream(hlsAudioUrl, "audio", jobId, 0.04, 0.78, trimStartSec, trimEndSec, signal);
        aBuf = aRes.bytes;
        aExt = aRes.isMp4Container ? "mp4" : "ts";
        aIsTs = !aRes.isMp4Container;
        aOffset = aRes.sliceStartSec;
      } else {
        throw new Error("No HLS media playlist URL provided.");
      }
    } else {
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
    }

    if (signal.aborted) throw new Error("Cancelled");

    let finalBytes;
    let mimeType = ext === "mp3" ? "audio/mpeg" : ext === "webm" ? "video/webm" : "video/mp4";

    if (!isHls && !hasTrim && ((mode === "video_only" && vBuf) || alreadyMuxed)) {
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
            ? "Trimming & muxing clip with FFmpeg WASM..."
            : "Muxing clean MP4 with FFmpeg WASM..."
      );
      core = await getFFmpegCore();
      const inVideo = `in_v_${jobId}.${vExt}`;
      const inAudio = `in_a_${jobId}.${aExt}`;
      const outName = `out_${jobId}.${ext}`;
      cleanupNames.push(outName);

      const args = ["-y"];
      const inputNames = [];
      if (vBuf) {
        core.FS.writeFile(inVideo, vBuf);
        vBuf = null; // Free JS buffer once copied into WASM FS
        cleanupNames.push(inVideo);
        inputNames.push(inVideo);
        if (hasTrim) {
          args.push("-ss", String(Math.max(0, trimStartSec - vOffset).toFixed(2)), "-to", String(Math.max(0.1, trimEndSec - vOffset).toFixed(2)));
        }
        args.push("-i", inVideo);
      }
      if (aBuf) {
        core.FS.writeFile(inAudio, aBuf);
        aBuf = null; // Free JS buffer once copied into WASM FS
        cleanupNames.push(inAudio);
        inputNames.push(inAudio);
        if (hasTrim) {
          args.push("-ss", String(Math.max(0, trimStartSec - aOffset).toFixed(2)), "-to", String(Math.max(0.1, trimEndSec - aOffset).toFixed(2)));
        }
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
        args.push("-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy");
        if (aIsTs && ext === "mp4") args.push("-bsf:a", "aac_adtstoasc");
        args.push("-shortest");
        if (ext === "mp4") args.push("-movflags", "+faststart");
        args.push(outName);
      }

      sendLog("ffmpeg", `Running: ffmpeg ${args.join(" ")}`);
      const rc = core.exec(...args);
      for (const n of inputNames) {
        try { core.FS.unlink(n); } catch {}
      }
      if (rc !== 0) {
        ffmpegCorePromise = null;
        throw new Error(`FFmpeg WASM exited with code ${rc}`);
      }
      finalBytes = new Uint8Array(core.FS.readFile(outName));
      try { core.FS.unlink(outName); } catch {}
    }

    sendProgress(jobId, 0.98, "98% • Saving", "Handing file off to browser Downloads...");
    const sizeBytes = finalBytes.byteLength;
    const blob = new Blob([finalBytes], { type: mimeType });
    finalBytes = null;
    const blobUrl = URL.createObjectURL(blob);

    chrome.runtime.sendMessage({
      type: "OFFSCREEN_DONE",
      jobId,
      title,
      thumbnailUrl,
      filename,
      mode,
      blobUrl,
      sizeBytes,
    });
  } catch (err) {
    if (/abort|memory|wasm/i.test(String(err?.message || err))) {
      ffmpegCorePromise = null;
    }
    if (!signal.aborted && err?.name !== "AbortError" && err?.message !== "Cancelled") {
      chrome.runtime.sendMessage({
        type: "OFFSCREEN_ERROR",
        jobId,
        error: err?.message || String(err),
        rawPayload: msg.rawPayload || null,
      });
    }
  } finally {
    if (core) {
      for (const n of cleanupNames) {
        try { core.FS.unlink(n); } catch {}
      }
    }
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

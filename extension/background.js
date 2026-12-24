import {
  formatDuration,
  resolveVideoInfo,
  sanitizeFilename,
  searchYouTube,
  selectStreams,
} from "./youtube-api.js";

const DEFAULT_RENDER_URL = "https://novalaunch-ytdlp-api.onrender.com";
const MAX_LOGS = 400;

const state = {
  isDownloading: false,
  currentTitle: "",
  statusText: "Ready.",
  detailText: "Idle — Auto engine ready (Browser FFmpeg WASM + Render yt-dlp).",
  progressFraction: 0,
  metricsText: "",
  activeJobId: null,
  activeBackend: "browser", // 'browser' | 'render'
  activeRenderJobId: null,
  lastCompleted: null,
  logs: [],
  showTerminal: false,
  engineMode: "auto", // 'auto' | 'browser' | 'render'
  renderUrl: DEFAULT_RENDER_URL,
  renderHealth: null,
};

const activeBlobDownloads = new Map();
let renderPollTimer = null;
let dnrReadyPromise = null;

async function ensureHeaderRules() {
  if (!chrome.declarativeNetRequest?.updateDynamicRules) return;
  if (!dnrReadyPromise) {
    dnrReadyPromise = (async () => {
      try {
        const extId = chrome.runtime.id;
        await chrome.declarativeNetRequest.updateDynamicRules({
          removeRuleIds: [1, 2, 3],
          addRules: [
            {
              id: 1,
              priority: 1,
              action: {
                type: "modifyHeaders",
                requestHeaders: [
                  { header: "origin", operation: "set", value: "https://www.youtube.com" },
                  { header: "referer", operation: "set", value: "https://www.youtube.com/" },
                ],
              },
              condition: {
                initiatorDomains: [extId],
                urlFilter: "||youtubei.googleapis.com/",
                resourceTypes: ["xmlhttprequest", "other"],
              },
            },
            {
              id: 2,
              priority: 1,
              action: {
                type: "modifyHeaders",
                requestHeaders: [
                  { header: "origin", operation: "set", value: "https://www.youtube.com" },
                  { header: "referer", operation: "set", value: "https://www.youtube.com/" },
                ],
              },
              condition: {
                initiatorDomains: [extId],
                urlFilter: "||youtube.com/youtubei/",
                resourceTypes: ["xmlhttprequest", "other"],
              },
            },
            {
              id: 3,
              priority: 1,
              action: {
                type: "modifyHeaders",
                requestHeaders: [
                  { header: "origin", operation: "remove" },
                  { header: "referer", operation: "remove" },
                ],
              },
              condition: {
                initiatorDomains: [extId],
                urlFilter: "||googlevideo.com/",
                resourceTypes: ["xmlhttprequest", "other"],
              },
            },
          ],
        });
      } catch (err) {
        dnrReadyPromise = null;
        appendLog("WARN", `Header rewrite setup warning: ${err?.message || err}`);
      }
    })();
  }
  return dnrReadyPromise;
}

chrome.runtime.onInstalled.addListener(() => {
  ensureHeaderRules();
});
chrome.runtime.onStartup.addListener(() => {
  ensureHeaderRules();
});
ensureHeaderRules();

function cleanRenderUrl(url) {
  return String(url || DEFAULT_RENDER_URL).trim().replace(/\/+$/, "") || DEFAULT_RENDER_URL;
}

function appendLog(tag, message) {
  const text = String(message || "").replace(/\r/g, "\n");
  if (!text.trim()) return;
  const now = new Date();
  const stamp = now.toTimeString().slice(0, 8);
  const newLines = [];
  for (const part of text.split("\n")) {
    const clean = part.trimEnd();
    if (!clean.trim()) continue;
    const formatted = `[${stamp}] [${tag}] ${clean}`;
    state.logs.push(formatted);
    if (state.logs.length > MAX_LOGS) state.logs.shift();
    newLines.push(formatted);
  }
  if (newLines.length > 0) {
    broadcastEvent({ type: "YTU_LOG_LINES", lines: newLines });
  }
}

function stateSnapshot() {
  return {
    isDownloading: state.isDownloading,
    currentTitle: state.currentTitle,
    statusText: state.statusText,
    detailText: state.detailText,
    progressFraction: state.progressFraction,
    metricsText: state.metricsText,
    activeJobId: state.activeJobId,
    activeBackend: state.activeBackend,
    lastCompleted: state.lastCompleted,
    showTerminal: state.showTerminal,
    engineMode: state.engineMode,
    renderUrl: state.renderUrl,
    renderHealth: state.renderHealth,
  };
}

function broadcastState() {
  broadcastEvent({ type: "YTU_STATE", state: stateSnapshot() });
}

function broadcastEvent(payload) {
  chrome.runtime.sendMessage(payload).catch(() => {});
  chrome.tabs.query(
    {
      url: [
        "https://oajdeeptturbo.github.io/*",
        "https://www.youtube.com/*",
        "https://m.youtube.com/*",
      ],
    },
    (tabs) => {
      for (const tab of tabs || []) {
        if (tab.id != null) {
          chrome.tabs.sendMessage(tab.id, payload).catch(() => {});
        }
      }
    }
  );
}

async function ensureOffscreen() {
  const contexts = await chrome.runtime.getContexts({
    contextTypes: ["OFFSCREEN_DOCUMENT"],
  });
  if (contexts.length > 0) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["BLOBS", "WORKERS"],
    justification: "Download YouTube media streams and merge/trim via local FFmpeg WASM.",
  });
}

chrome.downloads.onChanged.addListener((delta) => {
  const info = activeBlobDownloads.get(delta.id);
  if (!info) return;
  if (delta.state?.current === "complete" || delta.state?.current === "interrupted") {
    activeBlobDownloads.delete(delta.id);
    chrome.runtime
      .sendMessage({
        target: "offscreen",
        type: "REVOKE_BLOB",
        blobUrl: info.blobUrl,
      })
      .catch(() => {});
  }
});

async function checkRenderHealth() {
  const base = cleanRenderUrl(state.renderUrl);
  try {
    const controller = new AbortController();
    const t = setTimeout(() => controller.abort(), 35000);
    const resp = await fetch(`${base}/api/health`, { signal: controller.signal });
    clearTimeout(t);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    state.renderHealth = {
      ok: Boolean(data.ok),
      ytDlpVersion: data.yt_dlp_version || "unknown",
      ffmpegAvailable: Boolean(data.ffmpeg_available),
      checkedAt: Date.now(),
    };
    appendLog("render", `Connected to ${base} (yt-dlp ${state.renderHealth.ytDlpVersion})`);
  } catch (err) {
    state.renderHealth = { ok: false, error: err?.message || "Unreachable", checkedAt: Date.now() };
    appendLog("WARN", `Render health check failed: ${state.renderHealth.error}`);
  }
  broadcastState();
  return state.renderHealth;
}

async function searchViaRender(query, maxResults = 12) {
  const base = cleanRenderUrl(state.renderUrl);
  appendLog("render", `Searching via Render yt-dlp (${base}): ${query}`);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const resp = await fetch(`${base}/api/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, max_results: maxResults }),
      signal: controller.signal,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `Render search HTTP ${resp.status}`);
    }
    return (data.results || []).map((r) => ({
      videoId: r.video_id,
      title: r.title,
      url: r.url,
      channel: r.channel,
      durationSeconds: r.duration_seconds ?? null,
      durationText: r.duration_text || "Unknown",
      viewsText: r.view_count_text || "",
      thumbnailUrl: r.thumbnail_url || `https://i.ytimg.com/vi/${r.video_id}/hqdefault.jpg`,
    }));
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error("Render search timed out (backend may still be waking up).");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

async function runSearchWithMode(query, maxResults = 15) {
  await ensureHeaderRules();
  if (state.engineMode === "render") {
    return searchViaRender(query, maxResults);
  }
  try {
    return await searchYouTube(query, maxResults);
  } catch (browserErr) {
    if (state.engineMode === "auto") {
      appendLog("WARN", `Browser search failed (${browserErr.message}); falling back to Render yt-dlp...`);
      return searchViaRender(query, maxResults);
    }
    throw browserErr;
  }
}

function stopRenderPoll() {
  if (renderPollTimer) {
    clearInterval(renderPollTimer);
    renderPollTimer = null;
  }
}

async function startRenderDownload(payload, jobId, fallbackReason = "") {
  const base = cleanRenderUrl(state.renderUrl);
  const modeLabelMap = {
    video_audio: "Video + Audio",
    video_only: "Video Only",
    audio_only: "Audio Only",
  };
  const modeLabel = modeLabelMap[payload.mode] || "Video + Audio";
  const quality = payload.quality || "1080p";
  const trimEnabled = Boolean(payload.trimEnabled);
  const trimStart = trimEnabled ? formatDuration(payload.trimStartSec || 0) : "";
  const trimEnd = trimEnabled ? formatDuration(payload.trimEndSec || 0) : "";
  const targetUrl = payload.url || `https://www.youtube.com/watch?v=${payload.videoId}`;

  state.activeBackend = "render";
  state.statusText = `Render yt-dlp: ${state.currentTitle}`;
  state.detailText = "Starting yt-dlp + FFmpeg job on Render backend...";
  state.progressFraction = 0.05;
  state.metricsText = "Render Queued";
  broadcastState();

  appendLog("render", `Starting Render yt-dlp download [${modeLabel} / ${quality}]: ${targetUrl}`);
  const startCtrl = new AbortController();
  const startTimer = setTimeout(() => startCtrl.abort(), 35000);
  let resp;
  try {
    resp = await fetch(`${base}/api/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: targetUrl,
        quality,
        stream_mode: modeLabel,
        trim_start: trimStart,
        trim_end: trimEnd,
      }),
      signal: startCtrl.signal,
    });
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error("Render backend timed out starting download (free tier cold start). Retry in a few seconds.");
    }
    throw err;
  } finally {
    clearTimeout(startTimer);
  }
  const startData = await resp.json().catch(() => ({}));
  if (!resp.ok || !startData.job_id) {
    throw new Error(startData.detail || `Render download HTTP ${resp.status}`);
  }
  const renderJobId = startData.job_id;
  state.activeRenderJobId = renderJobId;

  stopRenderPoll();
  renderPollTimer = setInterval(async () => {
    if (!state.isDownloading || state.activeJobId !== jobId) {
      stopRenderPoll();
      return;
    }
    try {
      const jr = await fetch(`${base}/api/jobs/${renderJobId}`);
      if (!jr.ok) throw new Error(`Render job status HTTP ${jr.status}`);
      const job = await jr.json();

      const pct = Math.max(0, Math.min(100, Number(job.percent || 0)));
      state.progressFraction = pct / 100;
      state.metricsText = `${pct.toFixed(0)}% • ${job.speed || "--"} • ETA ${job.eta || "--"}`;
      state.detailText =
        job.status === "processing"
          ? "Merging / trimming with FFmpeg on Render..."
          : job.status === "completed"
            ? "Downloading processed file into Chrome Downloads..."
            : `Render yt-dlp downloading (${pct.toFixed(1)}%)...`;
      broadcastState();

      if (job.status === "completed") {
        stopRenderPoll();
        const dlUrl = `${base}/api/file/${renderJobId}`;
        const fname = sanitizeFilename(job.filename || `${state.currentTitle}.mp4`);
        chrome.downloads.download({ url: dlUrl, filename: fname, saveAs: false }, (downloadId) => {
          const dlErr = chrome.runtime.lastError;
          if (dlErr || downloadId == null) {
            const errMsg = dlErr?.message || "Browser failed saving Render file.";
            state.isDownloading = false;
            state.activeJobId = null;
            state.activeRenderJobId = null;
            state.progressFraction = 0;
            state.statusText = `Error: ${errMsg}`;
            state.detailText = `Failed: ${errMsg}`;
            state.metricsText = "Failed";
            appendLog("ERROR", errMsg);
            broadcastState();
            return;
          }
          state.isDownloading = false;
          state.activeJobId = null;
          state.activeRenderJobId = null;
          state.progressFraction = 1;
          state.statusText = `Saved (Render yt-dlp): ${job.filename || fname}`;
          state.detailText = "Completed via Render yt-dlp — saved to browser Downloads";
          state.metricsText = "100% • Complete";
          state.lastCompleted = {
            downloadId,
            title: state.currentTitle,
            filename: job.filename || fname,
            thumbnailUrl: payload.thumbnailUrl || `https://i.ytimg.com/vi/${payload.videoId}/hqdefault.jpg`,
            sizeBytes: Number(job.filesize_bytes || 0),
            mode: payload.mode || "video_audio",
          };
          appendLog("done", `Render download saved '${state.lastCompleted.filename}' (id=${downloadId})`);
          broadcastState();
        });
      } else if (job.status === "error" || job.status === "cancelled") {
        stopRenderPoll();
        const errMsg = job.error || "Render yt-dlp job failed.";
        const fullErr = fallbackReason
          ? `Browser: ${fallbackReason} | Render: ${errMsg}`
          : errMsg;
        state.isDownloading = false;
        state.activeJobId = null;
        state.activeRenderJobId = null;
        state.progressFraction = 0;
        state.statusText = job.status === "cancelled" ? "Cancelled." : `Error: ${fullErr}`;
        state.detailText = job.status === "cancelled" ? "Cancelled by user." : `Failed: ${fullErr}`;
        state.metricsText = job.status === "cancelled" ? "Cancelled" : "Failed";
        appendLog(job.status === "cancelled" ? "render" : "ERROR", state.detailText);
        broadcastState();
      }
    } catch (pollErr) {
      stopRenderPoll();
      state.isDownloading = false;
      state.activeJobId = null;
      state.activeRenderJobId = null;
      state.progressFraction = 0;
      state.statusText = `Error: ${pollErr.message}`;
      state.detailText = `Failed: ${pollErr.message}`;
      state.metricsText = "Failed";
      appendLog("ERROR", pollErr.message);
      broadcastState();
    }
  }, 750);
}

async function handleStartDownload(payload) {
  if (state.isDownloading) {
    throw new Error("A download is already in progress. Cancel or wait for it to finish.");
  }
  const jobId = `job_${Date.now()}`;
  const videoIdOrUrl = payload.url || payload.videoId;
  const mode = payload.mode || "video_audio";
  const quality = payload.quality || "1080p";
  const trimEnabled = Boolean(payload.trimEnabled);
  const trimStartSec = trimEnabled ? Number(payload.trimStartSec || 0) : null;
  const trimEndSec = trimEnabled ? Number(payload.trimEndSec || 0) : null;

  if (trimEnabled && (trimEndSec == null || trimStartSec == null || trimEndSec <= trimStartSec)) {
    throw new Error("Trim End time must be greater than Start time.");
  }

  state.isDownloading = true;
  state.activeJobId = jobId;
  state.activeRenderJobId = null;
  state.currentTitle = payload.title || "Resolving YouTube video...";
  state.statusText = `Preparing: ${state.currentTitle}`;
  state.progressFraction = 0.02;
  state.metricsText = "Starting...";

  if (state.engineMode === "render") {
    try {
      await startRenderDownload(payload, jobId);
      return;
    } catch (err) {
      state.isDownloading = false;
      state.activeJobId = null;
      state.progressFraction = 0;
      state.metricsText = "Failed";
      state.statusText = `Error: ${err.message}`;
      state.detailText = `Failed: ${err.message}`;
      appendLog("ERROR", err.message);
      broadcastState();
      throw err;
    }
  }

  state.activeBackend = "browser";
  state.detailText = "Fetching YouTube streams via your browser connection...";
  broadcastState();

  try {
    await ensureHeaderRules();
    appendLog("yt", `Resolving formats (${mode} / ${quality}): ${videoIdOrUrl}`);
    const playerData = await resolveVideoInfo(videoIdOrUrl);
    state.currentTitle = playerData.title;
    const picked = selectStreams(playerData, { mode, quality });

    appendLog(
      "yt",
      `Selected [${playerData.clientUsed}] -> video: ${picked.videoStream ? `${picked.videoStream.height}p ${picked.videoStream.mimeType}` : "none"}, audio: ${picked.audioStream ? picked.audioStream.mimeType : "none"}`
    );

    const trimTag = trimEnabled
      ? ` [trim ${formatDuration(trimStartSec).replace(":", "m")}s-${formatDuration(trimEndSec).replace(":", "m")}s]`
      : "";
    const modeTag = mode === "video_only" ? " [no-audio]" : "";
    const filename = `${sanitizeFilename(playerData.title)} [${playerData.videoId}]${modeTag}${trimTag}.${picked.ext}`;

    state.statusText = `Downloading: ${playerData.title}`;
    state.detailText = "Spinning up in-browser FFmpeg WASM processor...";
    broadcastState();

    await ensureOffscreen();
    chrome.runtime.sendMessage({
      target: "offscreen",
      type: "PROCESS_DOWNLOAD",
      jobId,
      title: playerData.title,
      thumbnailUrl: playerData.thumbnailUrl,
      filename,
      mode: picked.mode,
      ext: picked.ext,
      isHls: Boolean(picked.isHls),
      hlsVideoUrl: picked.hlsVideoUrl || null,
      hlsAudioUrl: picked.hlsAudioUrl || null,
      alreadyMuxed: Boolean(picked.alreadyMuxed),
      videoUrl: picked.videoStream?.url || null,
      videoBytes: Number(picked.videoStream?.contentLength || 0),
      audioUrl: picked.audioStream?.url || null,
      audioBytes: Number(picked.audioStream?.contentLength || 0),
      trimStartSec,
      trimEndSec,
      rawPayload: payload,
    });
  } catch (err) {
    if (state.engineMode === "auto") {
      appendLog("WARN", `Browser extraction hit error (${err.message}); switching to Render yt-dlp...`);
      try {
        await startRenderDownload(payload, jobId, err.message);
        return;
      } catch (renderErr) {
        err = new Error(`Browser: ${err.message} | Render: ${renderErr.message}`);
      }
    }
    state.isDownloading = false;
    state.activeJobId = null;
    state.progressFraction = 0;
    state.metricsText = "Failed";
    state.statusText = `Error: ${err.message}`;
    state.detailText = `Failed: ${err.message}`;
    appendLog("ERROR", err.message);
    broadcastState();
    throw err;
  }
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || typeof msg !== "object") return false;
  if (msg.target === "offscreen") return false;

  switch (msg.type) {
    case "GET_INIT_DATA": {
      sendResponse({ ok: true, state: stateSnapshot(), logs: state.logs });
      return false;
    }
    case "SET_SHOW_TERMINAL": {
      state.showTerminal = Boolean(msg.show);
      chrome.storage.local.set({ showTerminal: state.showTerminal });
      broadcastState();
      sendResponse({ ok: true });
      return false;
    }
    case "SET_ENGINE_CONFIG": {
      if (["auto", "browser", "render"].includes(msg.engineMode)) {
        state.engineMode = msg.engineMode;
      }
      if (msg.renderUrl) {
        state.renderUrl = cleanRenderUrl(msg.renderUrl);
      }
      chrome.storage.local.set({
        engineMode: state.engineMode,
        renderUrl: state.renderUrl,
      });
      appendLog("engine", `Engine mode -> ${state.engineMode} (Render: ${state.renderUrl})`);
      broadcastState();
      sendResponse({ ok: true });
      return false;
    }
    case "CHECK_RENDER_HEALTH": {
      checkRenderHealth().then((health) => sendResponse({ ok: true, health }));
      return true;
    }
    case "CLEAR_LOGS": {
      state.logs = [];
      broadcastEvent({ type: "YTU_LOGS_CLEARED" });
      sendResponse({ ok: true });
      return false;
    }
    case "SEARCH_YOUTUBE": {
      appendLog("search", `Searching (${state.engineMode}): ${msg.query}`);
      runSearchWithMode(msg.query, msg.maxResults || 15)
        .then((items) => sendResponse({ ok: true, items }))
        .catch((err) => {
          appendLog("ERROR", `Search error: ${err.message}`);
          sendResponse({ ok: false, error: err.message });
        });
      return true;
    }
    case "RESOLVE_VIDEO": {
      resolveVideoInfo(msg.videoIdOrUrl)
        .then((info) => sendResponse({ ok: true, info }))
        .catch((err) => sendResponse({ ok: false, error: err.message }));
      return true;
    }
    case "START_DOWNLOAD": {
      handleStartDownload(msg.payload || {})
        .then(() => sendResponse({ ok: true, jobId: state.activeJobId }))
        .catch((err) => sendResponse({ ok: false, error: err.message }));
      return true;
    }
    case "CANCEL_DOWNLOAD": {
      stopRenderPoll();
      if (state.activeBackend === "render" && state.activeRenderJobId) {
        const base = cleanRenderUrl(state.renderUrl);
        fetch(`${base}/api/cancel/${state.activeRenderJobId}`, { method: "POST" }).catch(() => {});
      }
      if (state.activeJobId) {
        chrome.runtime
          .sendMessage({
            target: "offscreen",
            type: "CANCEL_JOB",
            jobId: state.activeJobId,
          })
          .catch(() => {});
      }
      state.isDownloading = false;
      state.activeJobId = null;
      state.activeRenderJobId = null;
      state.progressFraction = 0;
      state.statusText = "Cancelled.";
      state.detailText = "Download cancelled by user.";
      state.metricsText = "Cancelled";
      appendLog("yt", "Download cancelled by user.");
      broadcastState();
      sendResponse({ ok: true });
      return false;
    }
    case "OPEN_STUDIO_TAB": {
      const suffix = msg.videoId ? `?v=${encodeURIComponent(msg.videoId)}` : "";
      chrome.tabs.create({ url: chrome.runtime.getURL(`studio.html${suffix}`) });
      sendResponse({ ok: true });
      return false;
    }
    case "OPEN_SITE_STUDIO": {
      chrome.tabs.create({ url: "https://oajdeeptturbo.github.io/#downloader" });
      sendResponse({ ok: true });
      return false;
    }
    case "OPEN_DOWNLOAD_FILE": {
      if (msg.downloadId != null) chrome.downloads.open(msg.downloadId);
      sendResponse({ ok: true });
      return false;
    }
    case "SHOW_DOWNLOAD_FOLDER": {
      if (msg.downloadId != null) chrome.downloads.show(msg.downloadId);
      sendResponse({ ok: true });
      return false;
    }
    case "OFFSCREEN_LOG": {
      appendLog(msg.tag || "ffmpeg", msg.message);
      return false;
    }
    case "OFFSCREEN_PROGRESS": {
      if (msg.jobId !== state.activeJobId) return false;
      state.progressFraction = Math.max(0, Math.min(1, Number(msg.fraction || 0)));
      state.metricsText = msg.metricsText || "";
      state.detailText = msg.detailText || state.detailText;
      broadcastState();
      return false;
    }
    case "OFFSCREEN_DONE": {
      if (msg.jobId !== state.activeJobId) return false;
      chrome.downloads.download(
        {
          url: msg.blobUrl,
          filename: msg.filename,
          saveAs: false,
        },
        (downloadId) => {
          const dlErr = chrome.runtime.lastError;
          if (dlErr || downloadId == null) {
            const errMsg = dlErr?.message || "Browser download save failed.";
            state.isDownloading = false;
            state.activeJobId = null;
            state.progressFraction = 0;
            state.statusText = `Error: ${errMsg}`;
            state.detailText = `Failed: ${errMsg}`;
            state.metricsText = "Failed";
            appendLog("ERROR", errMsg);
            broadcastState();
            return;
          }
          activeBlobDownloads.set(downloadId, { blobUrl: msg.blobUrl });
          state.isDownloading = false;
          state.activeJobId = null;
          state.progressFraction = 1;
          state.statusText = `Saved: ${msg.filename}`;
          state.detailText = "Completed via Browser FFmpeg WASM — saved to Downloads";
          state.metricsText = "100% • Complete";
          state.lastCompleted = {
            downloadId,
            title: msg.title,
            filename: msg.filename,
            thumbnailUrl: msg.thumbnailUrl,
            sizeBytes: msg.sizeBytes,
            mode: msg.mode,
          };
          appendLog("done", `Saved '${msg.filename}' (downloadId=${downloadId})`);
          broadcastState();
        }
      );
      return false;
    }
    case "OFFSCREEN_ERROR": {
      if (msg.jobId !== state.activeJobId) return false;
      if (state.engineMode === "auto" && msg.rawPayload) {
        appendLog("WARN", `Browser stream failed (${msg.error}); switching to Render yt-dlp...`);
        startRenderDownload(msg.rawPayload, msg.jobId, msg.error).catch((renderErr) => {
          state.isDownloading = false;
          state.activeJobId = null;
          state.progressFraction = 0;
          const combined = `Browser: ${msg.error} | Render: ${renderErr.message}`;
          state.statusText = `Error: ${combined}`;
          state.detailText = `Failed: ${combined}`;
          state.metricsText = "Failed";
          appendLog("ERROR", combined);
          broadcastState();
        });
        return false;
      }
      state.isDownloading = false;
      state.activeJobId = null;
      state.progressFraction = 0;
      state.statusText = `Error: ${msg.error}`;
      state.detailText = `Failed: ${msg.error}`;
      state.metricsText = "Failed";
      appendLog("ERROR", msg.error);
      broadcastState();
      return false;
    }
    default:
      return false;
  }
});

chrome.storage.local.get(["showTerminal", "engineMode", "renderUrl"], (res) => {
  if (typeof res.showTerminal === "boolean") state.showTerminal = res.showTerminal;
  if (["auto", "browser", "render"].includes(res.engineMode)) state.engineMode = res.engineMode;
  if (typeof res.renderUrl === "string" && res.renderUrl.trim()) {
    state.renderUrl = cleanRenderUrl(res.renderUrl);
  }
});

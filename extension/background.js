import {
  formatDuration,
  resolveVideoInfo,
  sanitizeFilename,
  searchYouTube,
  selectStreams,
} from "./youtube-api.js";

const MAX_LOGS = 400;
const state = {
  isDownloading: false,
  currentTitle: "",
  statusText: "Ready.",
  detailText: "Idle — browser network + FFmpeg WASM ready.",
  progressFraction: 0,
  metricsText: "",
  activeJobId: null,
  lastCompleted: null,
  logs: [],
  showTerminal: false,
};

const activeBlobDownloads = new Map();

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

function broadcastState() {
  broadcastEvent({
    type: "YTU_STATE",
    state: {
      isDownloading: state.isDownloading,
      currentTitle: state.currentTitle,
      statusText: state.statusText,
      detailText: state.detailText,
      progressFraction: state.progressFraction,
      metricsText: state.metricsText,
      activeJobId: state.activeJobId,
      lastCompleted: state.lastCompleted,
      showTerminal: state.showTerminal,
    },
  });
}

function broadcastEvent(payload) {
  chrome.runtime.sendMessage(payload).catch(() => {});
  chrome.tabs.query({ url: ["https://oajdeeptturbo.github.io/*"] }, (tabs) => {
    for (const tab of tabs || []) {
      if (tab.id != null) {
        chrome.tabs.sendMessage(tab.id, payload).catch(() => {});
      }
    }
  });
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
  state.currentTitle = payload.title || "Resolving YouTube video...";
  state.statusText = `Preparing: ${state.currentTitle}`;
  state.detailText = "Fetching YouTube streams via your browser connection...";
  state.progressFraction = 0.02;
  state.metricsText = "Starting...";
  broadcastState();

  try {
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
      alreadyMuxed: Boolean(picked.alreadyMuxed),
      videoUrl: picked.videoStream?.url || null,
      videoBytes: Number(picked.videoStream?.contentLength || 0),
      audioUrl: picked.audioStream?.url || null,
      audioBytes: Number(picked.audioStream?.contentLength || 0),
      trimStartSec,
      trimEndSec,
    });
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

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || typeof msg !== "object") return false;

  if (msg.target === "offscreen") return false;

  switch (msg.type) {
    case "GET_INIT_DATA": {
      sendResponse({
        ok: true,
        state: {
          isDownloading: state.isDownloading,
          currentTitle: state.currentTitle,
          statusText: state.statusText,
          detailText: state.detailText,
          progressFraction: state.progressFraction,
          metricsText: state.metricsText,
          activeJobId: state.activeJobId,
          lastCompleted: state.lastCompleted,
          showTerminal: state.showTerminal,
        },
        logs: state.logs,
      });
      return false;
    }
    case "SET_SHOW_TERMINAL": {
      state.showTerminal = Boolean(msg.show);
      chrome.storage.local.set({ showTerminal: state.showTerminal });
      broadcastState();
      sendResponse({ ok: true });
      return false;
    }
    case "CLEAR_LOGS": {
      state.logs = [];
      broadcastEvent({ type: "YTU_LOGS_CLEARED" });
      sendResponse({ ok: true });
      return false;
    }
    case "SEARCH_YOUTUBE": {
      appendLog("search", `Searching: ${msg.query}`);
      searchYouTube(msg.query, msg.maxResults || 15)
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
    // Messages emitted back from offscreen.js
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
          state.detailText = `Completed — saved to your browser Downloads folder`;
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

chrome.storage.local.get(["showTerminal"], (res) => {
  if (typeof res.showTerminal === "boolean") {
    state.showTerminal = res.showTerminal;
  }
});

const params = new URLSearchParams(location.search);
if (params.get("mode") === "popup") {
  document.body.classList.add("is-popup");
}

const el = {
  betaBanner: document.getElementById("beta-banner"),
  betaClose: document.getElementById("beta-close"),
  engineBadge: document.getElementById("engine-badge"),
  siteBtn: document.getElementById("site-btn"),
  expandBtn: document.getElementById("expand-btn"),
  optionsBtn: document.getElementById("options-btn"),
  searchInput: document.getElementById("search-input"),
  searchBtn: document.getElementById("search-btn"),
  resultsCount: document.getElementById("results-count"),
  resultsList: document.getElementById("results-list"),
  selThumb: document.getElementById("sel-thumb"),
  selTitle: document.getElementById("sel-title"),
  selSub: document.getElementById("sel-sub"),
  qualityLabel: document.getElementById("quality-label"),
  clipRangeLabel: document.getElementById("clip-range-label"),
  trimChips: document.getElementById("trim-chips"),
  trimBox: document.getElementById("trim-box"),
  trimStart: document.getElementById("trim-start"),
  trimEnd: document.getElementById("trim-end"),
  rangeStart: document.getElementById("range-start"),
  rangeEnd: document.getElementById("range-end"),
  clipLen: document.getElementById("clip-len"),
  downloadBtn: document.getElementById("download-btn"),
  cancelBtn: document.getElementById("cancel-btn"),
  terminalPanel: document.getElementById("terminal-panel"),
  termBody: document.getElementById("term-body"),
  copyLogsBtn: document.getElementById("copy-logs-btn"),
  clearLogsBtn: document.getElementById("clear-logs-btn"),
  hideLogsBtn: document.getElementById("hide-logs-btn"),
  statusText: document.getElementById("status-text"),
  metricsText: document.getElementById("metrics-text"),
  progressFill: document.getElementById("progress-fill"),
  detailText: document.getElementById("detail-text"),
  optionsModal: document.getElementById("options-modal"),
  optionsClose: document.getElementById("options-close"),
  toggleTerminal: document.getElementById("toggle-terminal"),
  engineModeSelect: document.getElementById("engine-mode-select"),
  renderUrlInput: document.getElementById("render-url-input"),
  testRenderBtn: document.getElementById("test-render-btn"),
  renderHealthTxt: document.getElementById("render-health-txt"),
  doneModal: document.getElementById("done-modal"),
  doneClose: document.getElementById("done-close"),
  doneThumb: document.getElementById("done-thumb"),
  doneTitle: document.getElementById("done-title"),
  doneMeta: document.getElementById("done-meta"),
  doneOpenBtn: document.getElementById("done-open-btn"),
  doneFolderBtn: document.getElementById("done-folder-btn"),
  doneLogsBtn: document.getElementById("done-logs-btn"),
  doneDismissBtn: document.getElementById("done-dismiss-btn"),
};

let selectedVideo = null;
let selectedMode = "video_audio";
let selectedQuality = "1080p";
let trimEnabled = false;
let isShortsContext = false;
let maxDurationSec = 300;
let lastSeenCompletedId = null;
let lastCompletedInfo = null;

function fmtDur(sec) {
  const s = Math.max(0, Math.round(Number(sec || 0)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function parseTs(str) {
  const cleaned = String(str || "").trim();
  if (/^\d+(\.\d+)?$/.test(cleaned)) return Number(cleaned);
  const p = cleaned.split(":").map(Number);
  if (p.length === 2 && !p.some(Number.isNaN)) return p[0] * 60 + p[1];
  if (p.length === 3 && !p.some(Number.isNaN)) return p[0] * 3600 + p[1] * 60 + p[2];
  return null;
}

function bindChipGroup(containerId, onSelect) {
  const row = document.getElementById(containerId);
  row.addEventListener("click", (e) => {
    const btn = e.target.closest(".bubble-chip");
    if (!btn || btn.disabled) return;
    row.querySelectorAll(".bubble-chip").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    onSelect(btn.dataset.val);
  });
}

bindChipGroup("mode-chips", (val) => {
  selectedMode = val;
  const isAudio = val === "audio_only";
  document.querySelectorAll("#quality-chips .bubble-chip").forEach((b) => (b.disabled = isAudio));
  el.qualityLabel.textContent = isAudio ? "Audio Output (192 kbps MP3)" : "Video Quality (720p – 4K)";
  el.downloadBtn.textContent = isAudio
    ? isShortsContext ? "Download Full Audio (MP3)" : "Download Audio (MP3)"
    : isShortsContext ? "Download Full Short" : "Download Selected Video";
});

bindChipGroup("quality-chips", (val) => {
  selectedQuality = val;
});

bindChipGroup("trim-chips", (val) => {
  trimEnabled = val === "trim";
  el.trimBox.classList.toggle("hidden", !trimEnabled);
});

function syncTrimUI(sVal, eVal) {
  let s = Math.max(0, Math.min(sVal, maxDurationSec - 1));
  let e = Math.max(s + 1, Math.min(eVal, maxDurationSec));
  el.rangeStart.value = String(Math.round(s));
  el.rangeEnd.value = String(Math.round(e));
  el.trimStart.value = fmtDur(s);
  el.trimEnd.value = fmtDur(e);
  el.clipLen.textContent = fmtDur(e - s);
}

el.rangeStart.addEventListener("input", () => syncTrimUI(Number(el.rangeStart.value), Number(el.rangeEnd.value)));
el.rangeEnd.addEventListener("input", () => syncTrimUI(Number(el.rangeStart.value), Number(el.rangeEnd.value)));
el.trimStart.addEventListener("change", () => {
  const s = parseTs(el.trimStart.value);
  const e = parseTs(el.trimEnd.value);
  if (s != null && e != null) syncTrimUI(s, e);
});
el.trimEnd.addEventListener("change", () => {
  const s = parseTs(el.trimStart.value);
  const e = parseTs(el.trimEnd.value);
  if (s != null && e != null) syncTrimUI(s, e);
});

function applyShortsMode(isShort) {
  isShortsContext = Boolean(isShort);
  el.clipRangeLabel?.classList.toggle("hidden", isShortsContext);
  el.trimChips?.classList.toggle("hidden", isShortsContext);
  if (isShortsContext) {
    trimEnabled = false;
    el.trimBox.classList.add("hidden");
    el.trimChips?.querySelectorAll(".bubble-chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.val === "full");
    });
  }
  const isAudio = selectedMode === "audio_only";
  el.downloadBtn.textContent = isAudio
    ? isShortsContext ? "Download Full Audio (MP3)" : "Download Audio (MP3)"
    : isShortsContext ? "Download Full Short" : "Download Selected Video";
}

function selectVideo(item, { preserveTrim = false } = {}) {
  selectedVideo = item;
  const shortByUrl = /youtube\.com\/shorts\//.test(el.searchInput.value) || Boolean(item.isShorts);
  applyShortsMode(shortByUrl);
  el.selTitle.textContent = item.title;
  el.selSub.textContent = `${item.channel} • ${item.durationText}`;
  if (item.thumbnailUrl) {
    el.selThumb.src = item.thumbnailUrl;
    el.selThumb.classList.remove("hidden");
  }
  maxDurationSec = Math.max(10, Math.round(item.durationSeconds || 300));
  el.rangeStart.max = String(maxDurationSec);
  el.rangeEnd.max = String(maxDurationSec);
  if (!preserveTrim || !trimEnabled) {
    syncTrimUI(0, maxDurationSec);
  }
  el.downloadBtn.disabled = false;

  el.resultsList.querySelectorAll(".result-card").forEach((card) => {
    card.classList.toggle("selected", card.dataset.vid === item.videoId);
  });
}

function renderResults(items, { preserveIfSame = false } = {}) {
  el.resultsCount.textContent = `${items.length} video(s)`;
  if (!items.length) {
    el.resultsList.innerHTML = '<div class="empty-state">No videos found. Try another query or paste a direct YouTube URL.</div>';
    return;
  }
  const sameAsCurrent = preserveIfSame && selectedVideo?.videoId === items[0]?.videoId;
  el.resultsList.innerHTML = "";
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "result-card";
    card.dataset.vid = item.videoId;
    card.innerHTML = `
      <img class="result-thumb" src="${item.thumbnailUrl || ""}" alt="" />
      <div class="result-meta">
        <div class="result-title"></div>
        <div class="result-sub"></div>
      </div>
    `;
    card.querySelector(".result-title").textContent = item.title;
    card.querySelector(".result-sub").textContent = `${item.channel} • ${item.durationText}${item.viewsText ? " • " + item.viewsText : ""}`;
    card.addEventListener("click", () => selectVideo(item));
    el.resultsList.appendChild(card);
  }
  selectVideo(items[0], { preserveTrim: sameAsCurrent });
}

let activeSearchSeq = 0;

async function runSearch(queryOverride, { silent = false } = {}) {
  const q = (queryOverride ?? el.searchInput.value).trim();
  if (!q) return;
  const seq = ++activeSearchSeq;
  el.searchInput.value = q;
  if (!silent) {
    el.searchBtn.disabled = true;
    el.searchBtn.textContent = "...";
    el.resultsList.innerHTML = '<div class="empty-state">Searching YouTube via your connection...</div>';
  }

  let settled = false;
  const safetyTimer = setTimeout(() => {
    if (settled || seq !== activeSearchSeq) return;
    settled = true;
    el.searchBtn.disabled = false;
    el.searchBtn.textContent = "Search";
    if (!silent) {
      el.resultsList.innerHTML = '<div class="empty-state">Search timed out. Try again or switch engine mode in Options.</div>';
    }
  }, 24000);

  chrome.runtime.sendMessage({ type: "SEARCH_YOUTUBE", query: q, maxResults: 15 }, (res) => {
    if (settled || seq !== activeSearchSeq) return;
    settled = true;
    clearTimeout(safetyTimer);
    el.searchBtn.disabled = false;
    el.searchBtn.textContent = "Search";
    const rtErr = chrome.runtime.lastError;
    if (rtErr || !res?.ok) {
      if (!silent) {
        const msg = rtErr?.message || res?.error || "Search failed";
        el.resultsList.innerHTML = `<div class="empty-state">Error: ${msg}</div>`;
      }
      return;
    }
    renderResults(res.items || [], { preserveIfSame: silent });
  });
}

el.searchBtn.addEventListener("click", () => runSearch());
el.searchInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") runSearch();
});

el.downloadBtn.addEventListener("click", () => {
  if (!selectedVideo) return;
  const s = parseTs(el.trimStart.value) ?? 0;
  const e = parseTs(el.trimEnd.value) ?? 0;
  chrome.runtime.sendMessage(
    {
      type: "START_DOWNLOAD",
      payload: {
        videoId: selectedVideo.videoId,
        url: selectedVideo.url,
        title: selectedVideo.title,
        thumbnailUrl: selectedVideo.thumbnailUrl,
        mode: selectedMode,
        quality: selectedQuality,
        trimEnabled,
        trimStartSec: s,
        trimEndSec: e,
      },
    },
    (res) => {
      if (res && !res.ok) {
        el.detailText.textContent = `Failed: ${res.error}`;
      }
    }
  );
});

el.cancelBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "CANCEL_DOWNLOAD" });
});

el.betaClose.addEventListener("click", () => el.betaBanner.classList.add("hidden"));
el.siteBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_SITE_STUDIO" });
});
el.expandBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "OPEN_STUDIO_TAB", videoId: selectedVideo?.videoId || "" });
});

el.optionsBtn.addEventListener("click", () => el.optionsModal.classList.remove("hidden"));
el.optionsClose.addEventListener("click", () => el.optionsModal.classList.add("hidden"));
el.toggleTerminal.addEventListener("change", () => {
  chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: el.toggleTerminal.checked });
});
el.engineModeSelect.addEventListener("change", () => {
  chrome.runtime.sendMessage({
    type: "SET_ENGINE_CONFIG",
    engineMode: el.engineModeSelect.value,
    renderUrl: el.renderUrlInput.value,
  });
});
el.renderUrlInput.addEventListener("change", () => {
  chrome.runtime.sendMessage({
    type: "SET_ENGINE_CONFIG",
    engineMode: el.engineModeSelect.value,
    renderUrl: el.renderUrlInput.value,
  });
});
el.testRenderBtn.addEventListener("click", () => {
  el.testRenderBtn.disabled = true;
  el.renderHealthTxt.textContent = "Waking Render yt-dlp backend (may take ~30s on free tier)...";
  chrome.runtime.sendMessage(
    {
      type: "SET_ENGINE_CONFIG",
      engineMode: el.engineModeSelect.value,
      renderUrl: el.renderUrlInput.value,
    },
    () => {
      chrome.runtime.sendMessage({ type: "CHECK_RENDER_HEALTH" }, (res) => {
        el.testRenderBtn.disabled = false;
        const h = res?.health;
        if (h?.ok) {
          el.renderHealthTxt.textContent = `Render Online • yt-dlp ${h.ytDlpVersion} • ${h.ffmpegAvailable ? "FFmpeg Ready" : "FFmpeg Missing"}`;
        } else {
          el.renderHealthTxt.textContent = `Render check failed: ${h?.error || "Unreachable"}`;
        }
      });
    }
  );
});
el.hideLogsBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: false });
});
el.clearLogsBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "CLEAR_LOGS" });
});
el.copyLogsBtn.addEventListener("click", () => {
  navigator.clipboard?.writeText(el.termBody.textContent || "");
});

function showDoneModal(done) {
  lastCompletedInfo = done;
  el.doneTitle.textContent = done.title;
  const mb = done.sizeBytes ? `${(done.sizeBytes / (1024 * 1024)).toFixed(1)} MB • ` : "";
  el.doneMeta.textContent = `${mb}${done.filename}`;
  if (done.thumbnailUrl) {
    el.doneThumb.src = done.thumbnailUrl;
    el.doneThumb.classList.remove("hidden");
  } else {
    el.doneThumb.classList.add("hidden");
  }
  el.doneModal.classList.remove("hidden");
}

el.doneClose.addEventListener("click", () => el.doneModal.classList.add("hidden"));
el.doneDismissBtn.addEventListener("click", () => el.doneModal.classList.add("hidden"));
el.doneOpenBtn.addEventListener("click", () => {
  if (lastCompletedInfo?.downloadId != null) {
    chrome.runtime.sendMessage({ type: "OPEN_DOWNLOAD_FILE", downloadId: lastCompletedInfo.downloadId });
  }
  el.doneModal.classList.add("hidden");
});
el.doneFolderBtn.addEventListener("click", () => {
  if (lastCompletedInfo?.downloadId != null) {
    chrome.runtime.sendMessage({ type: "SHOW_DOWNLOAD_FOLDER", downloadId: lastCompletedInfo.downloadId });
  }
  el.doneModal.classList.add("hidden");
});
el.doneLogsBtn.addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: true });
  el.doneModal.classList.add("hidden");
});

function applyState(st, isInitial = false) {
  if (!st) return;
  el.statusText.textContent = st.statusText || "Ready.";
  el.metricsText.textContent = st.metricsText || "";
  el.detailText.textContent = st.detailText || "";
  el.progressFill.style.width = `${Math.round((st.progressFraction || 0) * 100)}%`;
  el.downloadBtn.disabled = st.isDownloading || !selectedVideo;
  el.cancelBtn.disabled = !st.isDownloading;

  el.toggleTerminal.checked = Boolean(st.showTerminal);
  el.terminalPanel.classList.toggle("hidden", !st.showTerminal);

  if (st.engineMode && el.engineModeSelect.value !== st.engineMode) {
    el.engineModeSelect.value = st.engineMode;
  }
  if (st.renderUrl && document.activeElement !== el.renderUrlInput) {
    el.renderUrlInput.value = st.renderUrl;
  }
  el.engineBadge.textContent =
    st.engineMode === "render"
      ? "Render yt-dlp"
      : st.engineMode === "browser"
        ? "Browser WASM"
        : "Auto: WASM + Render";
  if (st.renderHealth?.ok) {
    el.renderHealthTxt.textContent = `Render Online • yt-dlp ${st.renderHealth.ytDlpVersion} • ${st.renderHealth.ffmpegAvailable ? "FFmpeg Ready" : "FFmpeg Missing"}`;
  }

  if (st.lastCompleted) {
    if (isInitial) {
      lastSeenCompletedId = st.lastCompleted.downloadId;
      lastCompletedInfo = st.lastCompleted;
    } else if (st.lastCompleted.downloadId !== lastSeenCompletedId) {
      lastSeenCompletedId = st.lastCompleted.downloadId;
      showDoneModal(st.lastCompleted);
    }
  }
}

function appendLogs(lines) {
  if (!lines?.length) return;
  const text = lines.join("\n") + "\n";
  el.termBody.textContent += text;
  el.termBody.scrollTop = el.termBody.scrollHeight;
}

chrome.runtime.onMessage.addListener((msg) => {
  if (msg?.type === "YTU_STATE") applyState(msg.state, false);
  if (msg?.type === "YTU_LOG_LINES") appendLogs(msg.lines);
  if (msg?.type === "YTU_LOGS_CLEARED") el.termBody.textContent = "";
});

chrome.runtime.sendMessage({ type: "GET_INIT_DATA" }, (res) => {
  if (res?.ok) {
    applyState(res.state, true);
    appendLogs(res.logs || []);
  }
});

function parseUrlVideoId(raw) {
  try {
    const u = new URL(raw);
    if (u.pathname === "/watch") return u.searchParams.get("v") || "";
    const m = u.pathname.match(/\/(?:shorts|embed|live)\/([a-zA-Z0-9_-]{11})/);
    return m ? m[1] : "";
  } catch {
    return "";
  }
}

// Auto-load video if opened from YouTube watch button or active YouTube tab
const initialVideo = params.get("v");
if (initialVideo) {
  runSearch(`https://www.youtube.com/watch?v=${initialVideo}`);
} else if (params.get("mode") === "popup") {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs?.[0];
    const url = tab?.url || "";
    if (/youtube\.com\/(watch|shorts)/.test(url)) {
      el.searchInput.value = url;
      const vid = parseUrlVideoId(url);
      if (tab?.id != null) {
        chrome.tabs.sendMessage(tab.id, { type: "GET_PAGE_VIDEO_INFO" }, (pageRes) => {
          const ignoreErr = chrome.runtime.lastError;
          if (!ignoreErr && pageRes?.ok && pageRes.item?.videoId) {
            renderResults([pageRes.item]);
            // Silently refine exact duration/info in the background without blocking UI
            runSearch(url, { silent: true });
          } else if (vid) {
            // Instant tab fallback even before content script responds
            renderResults([
              {
                videoId: vid,
                title: (tab.title || `YouTube Video (${vid})`).replace(/\s*-\s*YouTube$/, ""),
                url: `https://www.youtube.com/watch?v=${vid}`,
                channel: "YouTube",
                durationSeconds: null,
                durationText: "Loading...",
                viewsText: "",
                thumbnailUrl: `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`,
              },
            ]);
            runSearch(url, { silent: true });
          } else {
            runSearch(url);
          }
        });
      } else {
        runSearch(url);
      }
    }
  });
}

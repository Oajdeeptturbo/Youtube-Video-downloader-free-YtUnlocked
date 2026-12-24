(() => {
  const BTN_ID = "yt-unlocked-ext-btn";
  const ROW_ID = "yt-unlocked-watch-row";
  const SHORTS_POPUP_ID = "yt-unlocked-shorts-popup";
  const GITHUB_URL = "https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked";

  let selectedMode = "video_audio";
  let selectedQuality = "1080p";
  let trimEnabled = false;
  let currentVideoId = "";
  let maxDurSec = 300;
  let trimDirty = false;
  let lastSeenCompletedId = null;
  let lastCompletedInfo = null;
  let optionsOpen = false;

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

  function getWatchInfo() {
    try {
      const u = new URL(location.href);
      if (u.pathname === "/watch") {
        return { isWatch: true, isShorts: false, videoId: u.searchParams.get("v") || "" };
      }
      const m = u.pathname.match(/\/shorts\/([a-zA-Z0-9_-]{11})/);
      if (m) return { isWatch: false, isShorts: true, videoId: m[1] };
    } catch {}
    return { isWatch: false, isShorts: false, videoId: "" };
  }

  function readLiveVideoElement() {
    const vids = Array.from(document.querySelectorAll("video"));
    return vids.find((v) => v.readyState > 0 && Number.isFinite(v.duration) && v.duration > 0) || vids[0] || null;
  }

  function readPageMetadata() {
    const { isWatch, isShorts, videoId } = getWatchInfo();
    if (!videoId) return null;

    let title = "";
    if (isWatch) {
      title =
        document.querySelector("ytd-watch-metadata #title h1 yt-formatted-string")?.textContent?.trim() ||
        document.querySelector("ytd-watch-metadata h1")?.textContent?.trim() ||
        "";
    } else if (isShorts) {
      title =
        document.querySelector("ytd-reel-video-renderer[is-active] h2.title")?.textContent?.trim() ||
        "";
    }
    if (!title) {
      title = document.title.replace(/\s*-\s*YouTube$/, "").trim() || `YouTube Video (${videoId})`;
    }

    const channel =
      document.querySelector("ytd-watch-metadata #channel-name a")?.textContent?.trim() ||
      document.querySelector("ytd-reel-video-renderer[is-active] #channel-name a")?.textContent?.trim() ||
      "YouTube";

    const vEl = readLiveVideoElement();
    const rawDur = vEl && Number.isFinite(vEl.duration) && vEl.duration > 0 ? Math.round(vEl.duration) : null;

    return {
      videoId,
      isShorts,
      url: `https://www.youtube.com/watch?v=${videoId}`,
      title,
      channel,
      durationSeconds: rawDur,
      durationText: rawDur ? fmtDur(rawDur) : "Live / Ready",
      viewsText: "",
      thumbnailUrl: `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`,
    };
  }

  function buildWatchRow() {
    const row = document.createElement("section");
    row.id = ROW_ID;
    const iconUrl = chrome.runtime.getURL("icons/icon32.png");
    row.innerHTML = `
      <div class="ytu-bar-main">
        <div class="ytu-brand">
          <img src="${iconUrl}" alt="" class="ytu-logo" />
          <span class="ytu-pill">YT</span>
          <span class="ytu-word">UNLOCKED</span>
          <button type="button" class="ytu-engine-pill" id="ytu-engine-pill" title="Click to toggle Options">Auto</button>
        </div>

        <div class="ytu-group" id="ytu-mode-chips" aria-label="Stream Type">
          <button type="button" class="ytu-chip active" data-accent="crimson" data-val="video_audio">Video + Audio</button>
          <button type="button" class="ytu-chip" data-accent="crimson" data-val="video_only">Video Only</button>
          <button type="button" class="ytu-chip" data-accent="crimson" data-val="audio_only">Audio Only (MP3)</button>
        </div>

        <div class="ytu-group" id="ytu-quality-chips" aria-label="Video Quality">
          <button type="button" class="ytu-chip" data-accent="gold" data-val="720p">720p</button>
          <button type="button" class="ytu-chip active" data-accent="gold" data-val="1080p">1080p</button>
          <button type="button" class="ytu-chip" data-accent="gold" data-val="2K (1440p)">2K</button>
          <button type="button" class="ytu-chip" data-accent="gold" data-val="4K (2160p)">4K</button>
        </div>

        <div class="ytu-group" id="ytu-trim-chips" aria-label="Clip Range">
          <button type="button" class="ytu-chip active" data-accent="cyan" data-val="full">Full Video</button>
          <button type="button" class="ytu-chip" data-accent="cyan" data-val="trim">Trim Part</button>
        </div>

        <div class="ytu-actions">
          <button type="button" class="ytu-dl-btn" id="ytu-dl-btn">Download Video</button>
          <button type="button" class="ytu-btn ytu-danger hidden" id="ytu-cancel-btn">Cancel</button>
          <button type="button" class="ytu-btn" id="ytu-logs-btn" title="Show Live Terminal Logs">Logs</button>
          <button type="button" class="ytu-btn" id="ytu-opts-btn" title="Engine & Render Options">Options</button>
          <button type="button" class="ytu-btn" id="ytu-studio-btn" title="Open Full Studio Tab">Studio ↗</button>
        </div>
      </div>

      <div class="ytu-trim-drawer hidden" id="ytu-trim-drawer">
        <div class="ytu-trim-controls">
          <label class="ytu-ts-label">
            <span>Start</span>
            <input type="text" id="ytu-trim-start" value="00:00" />
            <button type="button" class="ytu-mark-btn" id="ytu-mark-start" title="Use current player timestamp">⏱ Mark</button>
          </label>
          <label class="ytu-ts-label">
            <span>End</span>
            <input type="text" id="ytu-trim-end" value="01:00" />
            <button type="button" class="ytu-mark-btn" id="ytu-mark-end" title="Use current player timestamp">⏱ Mark</button>
          </label>
          <span class="ytu-clip-badge" id="ytu-clip-len">Clip 01:00</span>
        </div>
        <div class="ytu-sliders">
          <input type="range" id="ytu-range-start" min="0" max="300" value="0" />
          <input type="range" id="ytu-range-end" min="0" max="300" value="300" />
        </div>
      </div>

      <div class="ytu-options-drawer hidden" id="ytu-options-drawer">
        <div class="ytu-opt-grid">
          <label class="ytu-opt-field">
            <span>Engine Mode (Zero OS Install)</span>
            <select id="ytu-engine-select">
              <option value="auto">Auto (Browser FFmpeg WASM → Render yt-dlp)</option>
              <option value="browser">Browser Only (Your Net + FFmpeg WASM)</option>
              <option value="render">Render Cloud yt-dlp (novalaunch-ytdlp-api)</option>
            </select>
          </label>
          <div class="ytu-opt-field">
            <span>Render yt-dlp API</span>
            <div class="ytu-opt-inline">
              <input type="url" id="ytu-render-url" placeholder="https://novalaunch-ytdlp-api.onrender.com" />
              <button type="button" class="ytu-btn" id="ytu-test-render">Test Render</button>
            </div>
          </div>
        </div>
        <div class="ytu-opt-footer">
          <span id="ytu-render-health">Solo Beta — zero local installs required.</span>
          <span class="ytu-credits">© SingedBeet || Oajdept Turbo • <a href="${GITHUB_URL}" target="_blank" rel="noopener noreferrer">GitHub ↗</a></span>
        </div>
      </div>

      <div class="ytu-progress-strip hidden" id="ytu-progress-strip">
        <div class="ytu-status-line">
          <span id="ytu-status-txt">Ready.</span>
          <span id="ytu-metrics-txt"></span>
        </div>
        <div class="ytu-track"><div class="ytu-fill" id="ytu-fill"></div></div>
        <div class="ytu-detail-txt" id="ytu-detail-txt">Idle</div>
      </div>

      <div class="ytu-done-strip hidden" id="ytu-done-strip">
        <img id="ytu-done-thumb" class="ytu-done-thumb hidden" alt="" />
        <div class="ytu-done-info">
          <div class="ytu-done-title" id="ytu-done-title">Download Complete</div>
          <div class="ytu-done-meta" id="ytu-done-meta"></div>
        </div>
        <div class="ytu-done-btns">
          <button type="button" class="ytu-btn ytu-emerald" id="ytu-done-open">Open Video / Play</button>
          <button type="button" class="ytu-btn ytu-cyan" id="ytu-done-folder">Show in Folder</button>
          <button type="button" class="ytu-btn ytu-gold" id="ytu-done-logs">Show Logs</button>
          <button type="button" class="ytu-btn" id="ytu-done-dismiss">✕</button>
        </div>
      </div>

      <div class="ytu-term-drawer hidden" id="ytu-term-drawer">
        <div class="ytu-term-head">
          <span>LIVE TERMINAL OUTPUT (yt / FFmpeg WASM / Render yt-dlp)</span>
          <div class="ytu-term-btns">
            <button type="button" class="ytu-btn sm" id="ytu-copy-logs">Copy</button>
            <button type="button" class="ytu-btn sm" id="ytu-clear-logs">Clear</button>
            <button type="button" class="ytu-btn sm" id="ytu-hide-logs">Hide</button>
          </div>
        </div>
        <pre class="ytu-term-body" id="ytu-term-body"></pre>
      </div>
    `;

    wireWatchRow(row);
    return row;
  }

  function wireWatchRow(row) {
    const q = (sel) => row.querySelector(sel);

    function bindChips(containerSel, onChange) {
      const box = q(containerSel);
      box.addEventListener("click", (e) => {
        const btn = e.target.closest(".ytu-chip");
        if (!btn || btn.disabled) return;
        box.querySelectorAll(".ytu-chip").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        onChange(btn.dataset.val);
      });
    }

    function syncTrim(sVal, eVal, userEdited = false) {
      if (userEdited) trimDirty = true;
      const limit = Math.max(10, Math.round(maxDurSec || 300));
      const s = Math.max(0, Math.min(Math.round(sVal), limit - 1));
      const e = Math.max(s + 1, Math.min(Math.round(eVal), limit));
      q("#ytu-range-start").max = String(limit);
      q("#ytu-range-end").max = String(limit);
      q("#ytu-range-start").value = String(s);
      q("#ytu-range-end").value = String(e);
      q("#ytu-trim-start").value = fmtDur(s);
      q("#ytu-trim-end").value = fmtDur(e);
      q("#ytu-clip-len").textContent = `Clip ${fmtDur(e - s)}`;
    }

    row._syncDurationFromPlayer = (forceReset = false) => {
      const vEl = readLiveVideoElement();
      if (vEl && Number.isFinite(vEl.duration) && vEl.duration > 1) {
        maxDurSec = Math.round(vEl.duration);
        if (forceReset || !trimDirty) {
          syncTrim(0, maxDurSec, false);
        } else {
          q("#ytu-range-start").max = String(maxDurSec);
          q("#ytu-range-end").max = String(maxDurSec);
        }
      }
    };

    bindChips("#ytu-mode-chips", (val) => {
      selectedMode = val;
      const isAudio = val === "audio_only";
      row.querySelectorAll("#ytu-quality-chips .ytu-chip").forEach((b) => (b.disabled = isAudio));
      q("#ytu-dl-btn").textContent = isAudio ? "Download MP3" : "Download Video";
    });

    bindChips("#ytu-quality-chips", (val) => {
      selectedQuality = val;
    });

    bindChips("#ytu-trim-chips", (val) => {
      trimEnabled = val === "trim";
      q("#ytu-trim-drawer").classList.toggle("hidden", !trimEnabled);
      if (trimEnabled) row._syncDurationFromPlayer(false);
    });

    q("#ytu-range-start").addEventListener("input", () =>
      syncTrim(Number(q("#ytu-range-start").value), Number(q("#ytu-range-end").value), true)
    );
    q("#ytu-range-end").addEventListener("input", () =>
      syncTrim(Number(q("#ytu-range-start").value), Number(q("#ytu-range-end").value), true)
    );
    q("#ytu-trim-start").addEventListener("change", () => {
      const s = parseTs(q("#ytu-trim-start").value);
      const e = parseTs(q("#ytu-trim-end").value);
      if (s != null && e != null) syncTrim(s, e, true);
    });
    q("#ytu-trim-end").addEventListener("change", () => {
      const s = parseTs(q("#ytu-trim-start").value);
      const e = parseTs(q("#ytu-trim-end").value);
      if (s != null && e != null) syncTrim(s, e, true);
    });

    q("#ytu-mark-start").addEventListener("click", () => {
      row._syncDurationFromPlayer(false);
      const vEl = readLiveVideoElement();
      const cur = vEl ? Math.floor(vEl.currentTime || 0) : 0;
      const endCur = parseTs(q("#ytu-trim-end").value) ?? maxDurSec;
      syncTrim(cur, Math.max(cur + 1, endCur), true);
    });

    q("#ytu-mark-end").addEventListener("click", () => {
      row._syncDurationFromPlayer(false);
      const vEl = readLiveVideoElement();
      const cur = vEl ? Math.ceil(vEl.currentTime || maxDurSec) : maxDurSec;
      const startCur = parseTs(q("#ytu-trim-start").value) ?? 0;
      syncTrim(Math.min(startCur, Math.max(0, cur - 1)), Math.max(1, cur), true);
    });

    q("#ytu-dl-btn").addEventListener("click", () => {
      const meta = readPageMetadata();
      if (!meta?.videoId) return;
      row._syncDurationFromPlayer(false);
      const s = parseTs(q("#ytu-trim-start").value) ?? 0;
      const e = parseTs(q("#ytu-trim-end").value) ?? maxDurSec;
      q("#ytu-done-strip").classList.add("hidden");
      q("#ytu-progress-strip").classList.remove("hidden");
      chrome.runtime.sendMessage(
        {
          type: "START_DOWNLOAD",
          payload: {
            videoId: meta.videoId,
            url: meta.url,
            title: meta.title,
            thumbnailUrl: meta.thumbnailUrl,
            mode: selectedMode,
            quality: selectedQuality,
            trimEnabled,
            trimStartSec: s,
            trimEndSec: e,
          },
        },
        (res) => {
          const rtErr = chrome.runtime.lastError;
          if (rtErr || (res && !res.ok)) {
            q("#ytu-status-txt").textContent = "Error";
            q("#ytu-detail-txt").textContent = rtErr?.message || res?.error || "Failed to start.";
          }
        }
      );
    });

    q("#ytu-cancel-btn").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "CANCEL_DOWNLOAD" });
    });

    q("#ytu-studio-btn").addEventListener("click", () => {
      const { videoId } = getWatchInfo();
      chrome.runtime.sendMessage({ type: "OPEN_STUDIO_TAB", videoId });
    });

    q("#ytu-logs-btn").addEventListener("click", () => {
      const isHidden = q("#ytu-term-drawer").classList.contains("hidden");
      chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: isHidden });
    });

    q("#ytu-hide-logs").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: false });
    });
    q("#ytu-clear-logs").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "CLEAR_LOGS" });
    });
    q("#ytu-copy-logs").addEventListener("click", () => {
      navigator.clipboard?.writeText(q("#ytu-term-body").textContent || "");
    });

    const toggleOptions = () => {
      optionsOpen = !optionsOpen;
      q("#ytu-options-drawer").classList.toggle("hidden", !optionsOpen);
    };
    q("#ytu-opts-btn").addEventListener("click", toggleOptions);
    q("#ytu-engine-pill").addEventListener("click", toggleOptions);

    q("#ytu-engine-select").addEventListener("change", () => {
      chrome.runtime.sendMessage({
        type: "SET_ENGINE_CONFIG",
        engineMode: q("#ytu-engine-select").value,
        renderUrl: q("#ytu-render-url").value,
      });
    });
    q("#ytu-render-url").addEventListener("change", () => {
      chrome.runtime.sendMessage({
        type: "SET_ENGINE_CONFIG",
        engineMode: q("#ytu-engine-select").value,
        renderUrl: q("#ytu-render-url").value,
      });
    });
    q("#ytu-test-render").addEventListener("click", () => {
      const btn = q("#ytu-test-render");
      btn.disabled = true;
      q("#ytu-render-health").textContent = "Checking Render yt-dlp (may take ~30s on free tier)...";
      chrome.runtime.sendMessage(
        {
          type: "SET_ENGINE_CONFIG",
          engineMode: q("#ytu-engine-select").value,
          renderUrl: q("#ytu-render-url").value,
        },
        () => {
          chrome.runtime.sendMessage({ type: "CHECK_RENDER_HEALTH" }, (res) => {
            btn.disabled = false;
            const h = res?.health;
            q("#ytu-render-health").textContent = h?.ok
              ? `Render Online • yt-dlp ${h.ytDlpVersion} • ${h.ffmpegAvailable ? "FFmpeg Ready" : "FFmpeg Missing"}`
              : `Render offline: ${h?.error || "Unreachable"}`;
          });
        }
      );
    });

    q("#ytu-done-dismiss").addEventListener("click", () => q("#ytu-done-strip").classList.add("hidden"));
    q("#ytu-done-open").addEventListener("click", () => {
      if (lastCompletedInfo?.downloadId != null) {
        chrome.runtime.sendMessage({ type: "OPEN_DOWNLOAD_FILE", downloadId: lastCompletedInfo.downloadId });
      }
    });
    q("#ytu-done-folder").addEventListener("click", () => {
      if (lastCompletedInfo?.downloadId != null) {
        chrome.runtime.sendMessage({ type: "SHOW_DOWNLOAD_FOLDER", downloadId: lastCompletedInfo.downloadId });
      }
    });
    q("#ytu-done-logs").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "SET_SHOW_TERMINAL", show: true });
    });

    chrome.runtime.sendMessage({ type: "GET_INIT_DATA" }, (res) => {
      if (chrome.runtime.lastError || !res?.ok) return;
      applyStateToRow(row, res.state, true);
      appendLogsToRow(row, res.logs || []);
    });
  }

  function applyStateToRow(row, st, isInitial = false) {
    if (!row || !st) return;
    const q = (sel) => row.querySelector(sel);

    q("#ytu-engine-pill").textContent =
      st.engineMode === "render" ? "Render" : st.engineMode === "browser" ? "WASM" : "Auto";
    if (st.engineMode && q("#ytu-engine-select").value !== st.engineMode) {
      q("#ytu-engine-select").value = st.engineMode;
    }
    if (st.renderUrl && document.activeElement !== q("#ytu-render-url")) {
      q("#ytu-render-url").value = st.renderUrl;
    }
    if (st.renderHealth?.ok) {
      q("#ytu-render-health").textContent = `Render Online • yt-dlp ${st.renderHealth.ytDlpVersion} • ${st.renderHealth.ffmpegAvailable ? "FFmpeg Ready" : "FFmpeg Missing"}`;
    }

    q("#ytu-term-drawer").classList.toggle("hidden", !st.showTerminal);

    const hasProgress = st.isDownloading || (st.progressFraction > 0 && st.progressFraction < 1) || String(st.statusText || "").startsWith("Error");
    q("#ytu-progress-strip").classList.toggle("hidden", !hasProgress && !st.isDownloading);

    q("#ytu-status-txt").textContent = st.statusText || "Ready.";
    q("#ytu-metrics-txt").textContent = st.metricsText || "";
    q("#ytu-detail-txt").textContent = st.detailText || "";
    q("#ytu-fill").style.width = `${Math.round((st.progressFraction || 0) * 100)}%`;

    q("#ytu-dl-btn").disabled = Boolean(st.isDownloading);
    q("#ytu-cancel-btn").classList.toggle("hidden", !st.isDownloading);

    if (st.lastCompleted) {
      if (isInitial) {
        lastSeenCompletedId = st.lastCompleted.downloadId;
        lastCompletedInfo = st.lastCompleted;
      } else if (st.lastCompleted.downloadId !== lastSeenCompletedId) {
        lastSeenCompletedId = st.lastCompleted.downloadId;
        lastCompletedInfo = st.lastCompleted;
        q("#ytu-done-title").textContent = st.lastCompleted.title || "Download Complete";
        const mb = st.lastCompleted.sizeBytes ? `${(st.lastCompleted.sizeBytes / (1024 * 1024)).toFixed(1)} MB • ` : "";
        q("#ytu-done-meta").textContent = `${mb}${st.lastCompleted.filename}`;
        if (st.lastCompleted.thumbnailUrl) {
          q("#ytu-done-thumb").src = st.lastCompleted.thumbnailUrl;
          q("#ytu-done-thumb").classList.remove("hidden");
        }
        q("#ytu-done-strip").classList.remove("hidden");
      }
    }
  }

  function appendLogsToRow(row, lines) {
    if (!row || !lines?.length) return;
    const pre = row.querySelector("#ytu-term-body");
    if (!pre) return;
    pre.textContent += lines.join("\n") + "\n";
    pre.scrollTop = pre.scrollHeight;
  }

  function buildShortsPopup() {
    const pop = document.createElement("div");
    pop.id = SHORTS_POPUP_ID;
    pop.className = "hidden";
    const iconUrl = chrome.runtime.getURL("icons/icon32.png");
    pop.innerHTML = `
      <div class="ytu-sp-head">
        <div class="ytu-sp-brand">
          <img src="${iconUrl}" alt="" class="ytu-logo" />
          <span class="ytu-pill">YT</span>
          <span class="ytu-word">UNLOCKED</span>
          <span class="ytu-sp-tag">SHORTS</span>
          <span class="ytu-engine-pill" id="ytu-sp-engine">Auto</span>
        </div>
        <div class="ytu-sp-head-btns">
          <button type="button" class="ytu-btn sm" id="ytu-sp-studio" title="Open Full Studio">Studio ↗</button>
          <button type="button" class="ytu-btn sm" id="ytu-sp-close" title="Close">✕</button>
        </div>
      </div>

      <div class="ytu-sp-title" id="ytu-sp-title">Ready to download full Short clip</div>

      <div class="ytu-sp-label">Stream Mode</div>
      <div class="ytu-group" id="ytu-sp-mode-chips">
        <button type="button" class="ytu-chip active" data-accent="crimson" data-val="video_audio">Video + Audio</button>
        <button type="button" class="ytu-chip" data-accent="crimson" data-val="video_only">Video Only</button>
        <button type="button" class="ytu-chip" data-accent="crimson" data-val="audio_only">Audio (MP3)</button>
      </div>

      <div class="ytu-sp-label" id="ytu-sp-q-label">Download Full Clip in Resolution</div>
      <div class="ytu-group" id="ytu-sp-quality-chips">
        <button type="button" class="ytu-chip" data-accent="gold" data-val="720p">720p</button>
        <button type="button" class="ytu-chip active" data-accent="gold" data-val="1080p">1080p</button>
        <button type="button" class="ytu-chip" data-accent="gold" data-val="2K (1440p)">2K</button>
        <button type="button" class="ytu-chip" data-accent="gold" data-val="4K (2160p)">4K</button>
      </div>

      <div class="ytu-sp-actions">
        <button type="button" class="ytu-dl-btn ytu-sp-dl" id="ytu-sp-dl">Download Full Clip</button>
        <button type="button" class="ytu-btn ytu-danger hidden" id="ytu-sp-cancel">Cancel</button>
      </div>

      <div class="ytu-progress-strip hidden" id="ytu-sp-progress">
        <div class="ytu-status-line">
          <span id="ytu-sp-status">Preparing...</span>
          <span id="ytu-sp-metrics"></span>
        </div>
        <div class="ytu-track"><div class="ytu-fill" id="ytu-sp-fill"></div></div>
        <div class="ytu-detail-txt" id="ytu-sp-detail"></div>
      </div>

      <div class="ytu-done-strip hidden" id="ytu-sp-done">
        <div class="ytu-done-info">
          <div class="ytu-done-title" id="ytu-sp-done-title">Download Complete</div>
          <div class="ytu-done-meta" id="ytu-sp-done-meta"></div>
        </div>
        <div class="ytu-done-btns">
          <button type="button" class="ytu-btn ytu-emerald sm" id="ytu-sp-open">Open</button>
          <button type="button" class="ytu-btn ytu-cyan sm" id="ytu-sp-folder">Folder</button>
        </div>
      </div>
    `;

    const q = (sel) => pop.querySelector(sel);
    let spMode = "video_audio";
    let spQuality = "1080p";

    const bind = (id, cb) => {
      const g = q(id);
      g.addEventListener("click", (e) => {
        const b = e.target.closest(".ytu-chip");
        if (!b || b.disabled) return;
        g.querySelectorAll(".ytu-chip").forEach((c) => c.classList.remove("active"));
        b.classList.add("active");
        cb(b.dataset.val);
      });
    };

    bind("#ytu-sp-mode-chips", (val) => {
      spMode = val;
      const isAudio = val === "audio_only";
      pop.querySelectorAll("#ytu-sp-quality-chips .ytu-chip").forEach((b) => (b.disabled = isAudio));
      q("#ytu-sp-q-label").textContent = isAudio ? "Audio Output (192 kbps MP3)" : "Download Full Clip in Resolution";
      q("#ytu-sp-dl").textContent = isAudio ? "Download Full Audio (MP3)" : "Download Full Clip";
    });

    bind("#ytu-sp-quality-chips", (val) => {
      spQuality = val;
    });

    q("#ytu-sp-close").addEventListener("click", () => pop.classList.add("hidden"));
    q("#ytu-sp-studio").addEventListener("click", () => {
      const active = getWatchInfo();
      chrome.runtime.sendMessage({ type: "OPEN_STUDIO_TAB", videoId: active.videoId });
    });

    q("#ytu-sp-dl").addEventListener("click", () => {
      const meta = readPageMetadata();
      if (!meta?.videoId) return;
      q("#ytu-sp-done").classList.add("hidden");
      q("#ytu-sp-progress").classList.remove("hidden");
      chrome.runtime.sendMessage(
        {
          type: "START_DOWNLOAD",
          payload: {
            videoId: meta.videoId,
            url: meta.url,
            title: meta.title,
            thumbnailUrl: meta.thumbnailUrl,
            mode: spMode,
            quality: spQuality,
            trimEnabled: false,
            trimStartSec: 0,
            trimEndSec: 0,
          },
        },
        (res) => {
          const rtErr = chrome.runtime.lastError;
          if (rtErr || (res && !res.ok)) {
            q("#ytu-sp-status").textContent = "Error";
            q("#ytu-sp-detail").textContent = rtErr?.message || res?.error || "Failed to start.";
          }
        }
      );
    });

    q("#ytu-sp-cancel").addEventListener("click", () => {
      chrome.runtime.sendMessage({ type: "CANCEL_DOWNLOAD" });
    });
    q("#ytu-sp-open").addEventListener("click", () => {
      if (lastCompletedInfo?.downloadId != null) {
        chrome.runtime.sendMessage({ type: "OPEN_DOWNLOAD_FILE", downloadId: lastCompletedInfo.downloadId });
      }
    });
    q("#ytu-sp-folder").addEventListener("click", () => {
      if (lastCompletedInfo?.downloadId != null) {
        chrome.runtime.sendMessage({ type: "SHOW_DOWNLOAD_FOLDER", downloadId: lastCompletedInfo.downloadId });
      }
    });

    chrome.runtime.sendMessage({ type: "GET_INIT_DATA" }, (res) => {
      if (!chrome.runtime.lastError && res?.ok) {
        applyStateToShortsPopup(pop, res.state, true);
      }
    });

    return pop;
  }

  function applyStateToShortsPopup(pop, st, isInitial = false) {
    if (!pop || !st) return;
    const q = (sel) => pop.querySelector(sel);
    q("#ytu-sp-engine").textContent =
      st.engineMode === "render" ? "Render" : st.engineMode === "browser" ? "WASM" : "Auto";
    const hasProgress = st.isDownloading || (st.progressFraction > 0 && st.progressFraction < 1) || String(st.statusText || "").startsWith("Error");
    q("#ytu-sp-progress").classList.toggle("hidden", !hasProgress && !st.isDownloading);
    q("#ytu-sp-status").textContent = st.statusText || "Ready.";
    q("#ytu-sp-metrics").textContent = st.metricsText || "";
    q("#ytu-sp-detail").textContent = st.detailText || "";
    q("#ytu-sp-fill").style.width = `${Math.round((st.progressFraction || 0) * 100)}%`;
    q("#ytu-sp-dl").disabled = Boolean(st.isDownloading);
    q("#ytu-sp-cancel").classList.toggle("hidden", !st.isDownloading);

    if (st.lastCompleted) {
      if (isInitial) {
        lastSeenCompletedId = st.lastCompleted.downloadId;
        lastCompletedInfo = st.lastCompleted;
      } else if (st.lastCompleted.downloadId !== lastSeenCompletedId) {
        lastSeenCompletedId = st.lastCompleted.downloadId;
        lastCompletedInfo = st.lastCompleted;
        q("#ytu-sp-done-title").textContent = "Saved Full Short!";
        const mb = st.lastCompleted.sizeBytes ? `${(st.lastCompleted.sizeBytes / (1024 * 1024)).toFixed(1)} MB • ` : "";
        q("#ytu-sp-done-meta").textContent = `${mb}${st.lastCompleted.filename}`;
        q("#ytu-sp-done").classList.remove("hidden");
      }
    }
  }

  function injectShortsButton(videoId) {
    if (!videoId) {
      document.getElementById(BTN_ID)?.remove();
      document.getElementById(SHORTS_POPUP_ID)?.remove();
      return;
    }
    const host =
      document.querySelector("ytd-reel-video-renderer[is-active] #actions") ||
      document.querySelector("ytd-reel-video-renderer[is-active] reel-action-bar-view-model") ||
      document.querySelector("ytd-reel-video-renderer #actions") ||
      document.querySelector("reel-action-bar-view-model") ||
      document.querySelector("ytd-reel-player-overlay-renderer #actions") ||
      document.querySelector("ytd-shorts") ||
      document.body;
    if (!host) return;

    const isFloating = host.tagName === "YTD-SHORTS" || host === document.body;
    let btn = document.getElementById(BTN_ID);
    let pop = document.getElementById(SHORTS_POPUP_ID);
    if (!pop) {
      pop = buildShortsPopup();
      document.body.appendChild(pop);
    }

    if (!btn) {
      btn = document.createElement("button");
      btn.id = BTN_ID;
      btn.type = "button";
      btn.title = "Download Full Short (720p-4K or MP3)";
      const iconUrl = chrome.runtime.getURL("icons/icon32.png");
      btn.innerHTML = `<img src="${iconUrl}" alt="" /><span>YT Unlocked</span>`;
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const activePop = document.getElementById(SHORTS_POPUP_ID);
        if (!activePop) return;
        const meta = readPageMetadata();
        if (meta?.title) {
          activePop.querySelector("#ytu-sp-title").textContent = meta.title;
        }
        activePop.classList.toggle("hidden");
      });
    }
    btn.classList.toggle("ytu-shorts-floating", isFloating);
    if (btn.parentElement !== host) {
      if (isFloating) host.appendChild(btn);
      else host.prepend(btn);
    }
  }

  function injectWatchRow(videoId) {
    if (!videoId) {
      document.getElementById(ROW_ID)?.remove();
      return;
    }

    // Place right below the video screen (#below) and above the title / channel Subscribe & Like row
    const metadataEl = document.querySelector("ytd-watch-flexy #below ytd-watch-metadata");
    const topRowEl = metadataEl?.querySelector("#above-the-fold #top-row");
    const belowEl = document.querySelector("ytd-watch-flexy #below");
    if (!belowEl && !topRowEl) return;

    let row = document.getElementById(ROW_ID);
    if (!row) {
      row = buildWatchRow();
      if (belowEl) {
        belowEl.prepend(row);
      } else {
        topRowEl.parentElement.insertBefore(row, topRowEl);
      }
    }

    if (videoId !== currentVideoId) {
      currentVideoId = videoId;
      trimDirty = false;
      row.querySelector("#ytu-done-strip")?.classList.add("hidden");
      setTimeout(() => row._syncDurationFromPlayer(true), 600);
      setTimeout(() => row._syncDurationFromPlayer(false), 1800);
    }
  }

  function refreshUI() {
    const { isWatch, isShorts, videoId } = getWatchInfo();
    if (isWatch && videoId) {
      document.getElementById(BTN_ID)?.remove();
      document.getElementById(SHORTS_POPUP_ID)?.remove();
      injectWatchRow(videoId);
    } else if (isShorts && videoId) {
      document.getElementById(ROW_ID)?.remove();
      injectShortsButton(videoId);
    } else {
      document.getElementById(ROW_ID)?.remove();
      document.getElementById(BTN_ID)?.remove();
      document.getElementById(SHORTS_POPUP_ID)?.remove();
    }
  }

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (!msg || typeof msg !== "object") return false;
    if (msg.type === "GET_PAGE_VIDEO_INFO") {
      const item = readPageMetadata();
      sendResponse(item ? { ok: true, item } : { ok: false });
      return false;
    }
    const row = document.getElementById(ROW_ID);
    const pop = document.getElementById(SHORTS_POPUP_ID);
    if (msg.type === "YTU_STATE") {
      if (row) applyStateToRow(row, msg.state, false);
      if (pop) applyStateToShortsPopup(pop, msg.state, false);
    }
    if (msg.type === "YTU_LOG_LINES" && row) appendLogsToRow(row, msg.lines);
    if (msg.type === "YTU_LOGS_CLEARED" && row) {
      const pre = row.querySelector("#ytu-term-body");
      if (pre) pre.textContent = "";
    }
    return false;
  });

  window.addEventListener("yt-navigate-finish", () => setTimeout(refreshUI, 350));
  const observer = new MutationObserver(() => {
    const { isWatch, isShorts, videoId } = getWatchInfo();
    if (isWatch && videoId && !document.getElementById(ROW_ID)) refreshUI();
    if (isShorts && videoId && !document.getElementById(BTN_ID)) refreshUI();
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
  setTimeout(refreshUI, 500);
})();

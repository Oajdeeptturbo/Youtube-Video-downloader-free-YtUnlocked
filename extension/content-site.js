(() => {
  const SOURCE_SITE = "yt-unlocked-site";
  const SOURCE_EXT = "yt-unlocked-extension";

  function postToPage(payload) {
    window.postMessage({ source: SOURCE_EXT, ...payload }, window.location.origin);
  }

  // Forward background state & log broadcasts straight to the website UI
  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg || typeof msg !== "object") return;
    if (msg.type === "YTU_STATE" || msg.type === "YTU_LOG_LINES" || msg.type === "YTU_LOGS_CLEARED") {
      postToPage({ event: msg });
    }
  });

  window.addEventListener("message", (event) => {
    if (event.source !== window) return;
    const data = event.data;
    if (!data || data.source !== SOURCE_SITE) return;

    if (data.action === "PING") {
      chrome.runtime.sendMessage({ type: "GET_INIT_DATA" }, (res) => {
        postToPage({
          requestId: data.requestId,
          ok: Boolean(res?.ok),
          version: chrome.runtime.getManifest().version,
          state: res?.state || null,
          logs: res?.logs || [],
        });
      });
      return;
    }

    chrome.runtime.sendMessage(data.message, (res) => {
      const err = chrome.runtime.lastError;
      postToPage({
        requestId: data.requestId,
        ...(err ? { ok: false, error: err.message } : res || { ok: false, error: "No response" }),
      });
    });
  });

  // Announce presence cleanly so oajdeeptturbo.github.io switches to Extension mode automatically
  postToPage({ event: { type: "YTU_EXT_HELLO", version: chrome.runtime.getManifest().version } });
  document.addEventListener("DOMContentLoaded", () => {
    postToPage({ event: { type: "YTU_EXT_HELLO", version: chrome.runtime.getManifest().version } });
  });
})();

(() => {
  const BTN_ID = "yt-unlocked-ext-btn";

  function getWatchVideoId() {
    try {
      const u = new URL(location.href);
      if (u.pathname === "/watch") return u.searchParams.get("v") || "";
      const m = u.pathname.match(/\/shorts\/([a-zA-Z0-9_-]{11})/);
      return m ? m[1] : "";
    } catch {
      return "";
    }
  }

  function injectButton() {
    const vid = getWatchVideoId();
    if (!vid) {
      document.getElementById(BTN_ID)?.remove();
      return;
    }

    const host =
      document.querySelector("#top-level-buttons-computed") ||
      document.querySelector("#actions-inner #top-level-buttons-computed") ||
      document.querySelector("ytd-watch-metadata #actions");
    if (!host) return;

    let btn = document.getElementById(BTN_ID);
    if (!btn) {
      btn = document.createElement("button");
      btn.id = BTN_ID;
      btn.type = "button";
      btn.title = "Open in YT Unlocked Studio (720p-4K, MP3, Trim)";
      const iconUrl = chrome.runtime.getURL("icons/icon32.png");
      btn.innerHTML = `<img src="${iconUrl}" alt="" /><span>YT Unlocked</span>`;
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const activeVid = getWatchVideoId();
        chrome.runtime.sendMessage({ type: "OPEN_STUDIO_TAB", videoId: activeVid });
      });
      host.prepend(btn);
    }
  }

  window.addEventListener("yt-navigate-finish", () => setTimeout(injectButton, 350));
  const observer = new MutationObserver(() => {
    if (!document.getElementById(BTN_ID)) injectButton();
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
  setTimeout(injectButton, 500);
})();

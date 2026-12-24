export const GITHUB_REPO_URL =
  "https://github.com/Oajdeeptturbo/Youtube-Video-downloader-free-YtUnlocked";

export function extractYoutubeId(input) {
  const raw = String(input || "").trim();
  if (!raw) return "";
  if (/^[a-zA-Z0-9_-]{11}$/.test(raw)) return raw;
  try {
    const u = new URL(raw);
    if (u.hostname.includes("youtu.be")) {
      return u.pathname.replace(/^\/+/, "").split("/")[0] || "";
    }
    const v = u.searchParams.get("v");
    if (v) return v;
    const m = u.pathname.match(/\/(?:shorts|embed|live)\/([a-zA-Z0-9_-]{11})/);
    if (m) return m[1];
  } catch {
    // Not a full URL
  }
  const m2 = raw.match(/(?:v=|youtu\.be\/|shorts\/)([a-zA-Z0-9_-]{11})/);
  return m2 ? m2[1] : "";
}

export function isUrl(text) {
  const t = String(text || "").trim();
  return /^https?:\/\//i.test(t);
}

export function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(seconds) || seconds < 0) return "Live / Unknown";
  const total = Math.max(0, Math.round(Number(seconds)));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function parseTimestamp(value) {
  const cleaned = String(value || "").trim();
  if (!cleaned) throw new Error("Timestamp cannot be empty.");
  if (/^\d+(\.\d+)?$/.test(cleaned)) return Number(cleaned);
  const parts = cleaned.split(":");
  if (parts.length === 2) {
    return Number(parts[0]) * 60 + Number(parts[1]);
  }
  if (parts.length === 3) {
    return Number(parts[0]) * 3600 + Number(parts[1]) * 60 + Number(parts[2]);
  }
  throw new Error(`Invalid timestamp '${value}'. Use SS, MM:SS, or HH:MM:SS.`);
}

export function sanitizeFilename(name) {
  return String(name || "yt_unlocked_video")
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, "_")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 110);
}

function runsText(obj) {
  if (!obj) return "";
  if (typeof obj.simpleText === "string") return obj.simpleText;
  if (Array.isArray(obj.runs)) {
    return obj.runs.map((r) => r?.text || "").join("");
  }
  return "";
}

function parseSearchJson(root, maxResults = 15) {
  const results = [];
  const seen = new Set();

  function visit(node) {
    if (!node || results.length >= maxResults) return;
    if (Array.isArray(node)) {
      for (const item of node) {
        if (results.length >= maxResults) break;
        visit(item);
      }
      return;
    }
    if (typeof node === "object") {
      const vr = node.videoRenderer || node.compactVideoRenderer;
      if (vr && vr.videoId) {
        const vid = String(vr.videoId);
        if (!seen.has(vid)) {
          seen.add(vid);
          const title = runsText(vr.title) || "Untitled video";
          const channel =
            runsText(vr.ownerText) ||
            runsText(vr.longBylineText) ||
            runsText(vr.shortBylineText) ||
            "YouTube";
          const durText = runsText(vr.lengthText).trim();
          let durSec = null;
          if (durText) {
            try {
              durSec = parseTimestamp(durText);
            } catch {
              durSec = null;
            }
          }
          const viewsRaw = (
            runsText(vr.shortViewCountText) || runsText(vr.viewCountText)
          ).trim();
          const views =
            viewsRaw && !/view|watching/i.test(viewsRaw)
              ? `${viewsRaw} views`
              : viewsRaw;
          const thumbs = vr.thumbnail?.thumbnails || [];
          const thumbUrl =
            thumbs[thumbs.length - 1]?.url ||
            `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`;

          results.push({
            videoId: vid,
            title,
            url: `https://www.youtube.com/watch?v=${vid}`,
            channel,
            durationSeconds: durSec,
            durationText: durText || "Live / Unknown",
            viewsText: views,
            thumbnailUrl: thumbUrl,
          });
        }
        return;
      }
      for (const val of Object.values(node)) {
        if (results.length >= maxResults) break;
        visit(val);
      }
    }
  }

  visit(root);
  return results;
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (err?.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchBasicVideoMeta(videoIdOrUrl) {
  const vid = extractYoutubeId(videoIdOrUrl);
  if (!vid) return null;
  try {
    const resp = await fetchWithTimeout(
      `https://www.youtube.com/oembed?url=${encodeURIComponent(`https://www.youtube.com/watch?v=${vid}`)}&format=json`,
      { credentials: "omit" },
      4500
    );
    if (!resp.ok) return null;
    const data = await resp.json();
    return {
      videoId: vid,
      title: data.title || `YouTube Video (${vid})`,
      url: `https://www.youtube.com/watch?v=${vid}`,
      channel: data.author_name || "YouTube",
      durationSeconds: null,
      durationText: "Unknown",
      viewsText: "",
      thumbnailUrl: data.thumbnail_url || `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`,
    };
  } catch {
    return null;
  }
}

export async function searchYouTube(query, maxResults = 15) {
  const cleaned = String(query || "").trim();
  if (!cleaned) return [];

  if (isUrl(cleaned)) {
    const vid = extractYoutubeId(cleaned);
    if (!vid) throw new Error("Could not extract YouTube video ID from that URL.");
    try {
      const info = await resolveVideoInfo(vid);
      return [
        {
          videoId: info.videoId,
          title: info.title,
          url: info.url,
          channel: info.channel,
          durationSeconds: info.durationSeconds,
          durationText: info.durationText,
          viewsText: info.viewsText,
          thumbnailUrl: info.thumbnailUrl,
        },
      ];
    } catch (resolveErr) {
      const oembed = await fetchBasicVideoMeta(vid);
      if (oembed) return [oembed];
      throw resolveErr;
    }
  }

  try {
    const resp = await fetchWithTimeout(
      "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
      {
        method: "POST",
        credentials: "omit",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          context: {
            client: {
              clientName: "WEB",
              clientVersion: "2.20241201.00.00",
              hl: "en",
              gl: "US",
            },
          },
          query: cleaned,
          params: "EgIQAQ==",
        }),
      },
      8000
    );
    if (resp.ok) {
      const json = await resp.json();
      const parsed = parseSearchJson(json, maxResults);
      if (parsed.length > 0) return parsed;
    }
  } catch {
    // Fallback to watch/results HTML scrape
  }

  const encoded = encodeURIComponent(cleaned);
  const htmlResp = await fetchWithTimeout(
    `https://www.youtube.com/results?search_query=${encoded}&sp=EgIQAQ%3D%3D`,
    { credentials: "omit" },
    8000
  );
  if (!htmlResp.ok) throw new Error(`Search failed (${htmlResp.status})`);
  const html = await htmlResp.text();
  const match = html.match(/var ytInitialData\s*=\s*(\{.*?\});<\/script>/);
  if (!match) return [];
  return parseSearchJson(JSON.parse(match[1]), maxResults);
}

const PLAYER_CLIENTS = [
  {
    name: "ANDROID_VR",
    client: {
      clientName: "ANDROID_VR",
      clientVersion: "1.60.19",
      deviceMake: "Oculus",
      deviceModel: "Quest 3",
      osName: "Android",
      osVersion: "12L",
      androidSdkVersion: 32,
      hl: "en",
      gl: "US",
    },
  },
  {
    name: "ANDROID",
    client: {
      clientName: "ANDROID",
      clientVersion: "20.10.38",
      androidSdkVersion: 34,
      hl: "en",
      gl: "US",
    },
  },
  {
    name: "IOS",
    client: {
      clientName: "IOS",
      clientVersion: "20.10.4",
      deviceMake: "Apple",
      deviceModel: "iPhone16,2",
      osName: "iPhone",
      osVersion: "18.3.2.22D82",
      hl: "en",
      gl: "US",
    },
  },
];

export async function resolveVideoInfo(videoIdOrUrl) {
  const vid = extractYoutubeId(videoIdOrUrl);
  if (!vid) throw new Error("Invalid YouTube video ID or URL.");

  let lastReason = "Failed to fetch YouTube stream metadata.";
  const attempts = [
    ...PLAYER_CLIENTS.map((p) => ({
      preset: p,
      host: "https://youtubei.googleapis.com",
      credentials: "omit",
    })),
    {
      preset: PLAYER_CLIENTS[1], // ANDROID with YouTube session cookies if anonymous failed
      host: "https://www.youtube.com",
      credentials: "include",
    },
  ];

  for (const attempt of attempts) {
    const { preset, host, credentials } = attempt;
    try {
      const resp = await fetchWithTimeout(
        `${host}/youtubei/v1/player?prettyPrint=false`,
        {
          method: "POST",
          credentials,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            videoId: vid,
            context: { client: preset.client },
            contentCheckOk: true,
            racyCheckOk: true,
          }),
        },
        6500
      );
      if (!resp.ok) {
        lastReason = `Innertube ${preset.name} returned HTTP ${resp.status}`;
        continue;
      }
      const data = await resp.json();
      const status = data?.playabilityStatus?.status;
      const sd = data?.streamingData;
      const adaptive = (sd?.adaptiveFormats || []).filter((f) => Boolean(f.url));
      const muxed = (sd?.formats || []).filter((f) => Boolean(f.url));

      if (status !== "OK" || (adaptive.length === 0 && muxed.length === 0)) {
        lastReason = data?.playabilityStatus?.reason || `Playability status: ${status || "UNKNOWN"}`;
        continue;
      }

      const vd = data.videoDetails || {};
      const durSec = vd.lengthSeconds ? Number(vd.lengthSeconds) : null;
      const thumbs = vd.thumbnail?.thumbnails || [];
      const thumbUrl =
        thumbs[thumbs.length - 1]?.url || `https://i.ytimg.com/vi/${vid}/hqdefault.jpg`;

      return {
        videoId: vid,
        title: vd.title || `YouTube Video (${vid})`,
        url: `https://www.youtube.com/watch?v=${vid}`,
        channel: vd.author || "YouTube",
        durationSeconds: durSec,
        durationText: formatDuration(durSec),
        viewsText: vd.viewCount ? `${Number(vd.viewCount).toLocaleString()} views` : "",
        thumbnailUrl: thumbUrl,
        clientUsed: preset.name,
        muxedFormats: muxed,
        adaptiveFormats: adaptive,
      };
    } catch (err) {
      lastReason = err?.message || String(err);
    }
  }

  throw new Error(lastReason);
}

const QUALITY_HEIGHT = {
  "720p": 720,
  "1080p": 1080,
  "2K (1440p)": 1440,
  "4K (2160p)": 2160,
};

export function selectStreams(playerData, { mode = "video_audio", quality = "1080p" } = {}) {
  const maxHeight = QUALITY_HEIGHT[quality] || 1080;
  const adaptive = playerData.adaptiveFormats || [];
  const muxed = playerData.muxedFormats || [];
  const effRes = (f) => Math.min(f.width || f.height || 0, f.height || 0);

  const videoOnly = adaptive
    .filter((f) => String(f.mimeType || "").startsWith("video/") && effRes(f) > 0 && effRes(f) <= maxHeight)
    .sort((a, b) => {
      if (effRes(b) !== effRes(a)) return effRes(b) - effRes(a);
      const aMp4 = String(a.mimeType || "").includes("video/mp4") ? 1 : 0;
      const bMp4 = String(b.mimeType || "").includes("video/mp4") ? 1 : 0;
      if (bMp4 !== aMp4) return bMp4 - aMp4;
      const aAvc = String(a.mimeType || "").includes("avc1") ? 1 : 0;
      const bAvc = String(b.mimeType || "").includes("avc1") ? 1 : 0;
      if (bAvc !== aAvc) return bAvc - aAvc;
      return (b.bitrate || 0) - (a.bitrate || 0);
    });

  const allVideos = adaptive
    .filter((f) => String(f.mimeType || "").startsWith("video/"))
    .sort((a, b) => effRes(a) - effRes(b));

  const chosenVideo = videoOnly[0] || allVideos[0] || null;

  const audios = adaptive
    .filter((f) => String(f.mimeType || "").startsWith("audio/"))
    .sort((a, b) => {
      const aMp4 = String(a.mimeType || "").includes("audio/mp4") ? 1 : 0;
      const bMp4 = String(b.mimeType || "").includes("audio/mp4") ? 1 : 0;
      if (bMp4 !== aMp4) return bMp4 - aMp4;
      return (b.bitrate || 0) - (a.bitrate || 0);
    });
  const chosenAudio = audios[0] || null;

  if (mode === "audio_only") {
    if (!chosenAudio) throw new Error("No audio stream found for this video.");
    return { mode, videoStream: null, audioStream: chosenAudio, ext: "mp3" };
  }

  if (mode === "video_only") {
    const v = chosenVideo || muxed[muxed.length - 1];
    if (!v) throw new Error("No video stream found.");
    const isWebm = String(v.mimeType || "").includes("webm");
    return { mode, videoStream: v, audioStream: null, ext: isWebm ? "webm" : "mp4" };
  }

  // video_audio
  if (chosenVideo && chosenAudio) {
    const vIsMp4 = String(chosenVideo.mimeType || "").includes("video/mp4");
    const aIsMp4 = String(chosenAudio.mimeType || "").includes("audio/mp4");
    const matchingAudio = vIsMp4
      ? audios.find((a) => String(a.mimeType || "").includes("audio/mp4")) || chosenAudio
      : audios.find((a) => String(a.mimeType || "").includes("audio/webm")) || chosenAudio;
    const ext = vIsMp4 && aIsMp4 ? "mp4" : !vIsMp4 && !aIsMp4 ? "webm" : "mkv";
    return { mode, videoStream: chosenVideo, audioStream: matchingAudio, ext };
  }

  const bestMuxed = muxed[muxed.length - 1];
  if (!bestMuxed) throw new Error("No compatible video+audio streams found.");
  return { mode, videoStream: bestMuxed, audioStream: null, ext: "mp4", alreadyMuxed: true };
}

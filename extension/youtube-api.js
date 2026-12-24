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

const REMOTE_CONFIG_URL = "https://oajdeeptturbo.github.io/extractor-config.json";
const CONFIG_TTL_MS = 6 * 60 * 60 * 1000;

let activeVisionOs = {
  clientName: "VISIONOS",
  clientVersion: "1.02",
  deviceMake: "Apple",
  deviceModel: "RealityDevice17,1",
  userAgent:
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15",
  osName: "visionOS",
  osVersion: "26.5.23O471",
  clientNameHeader: "101",
};

let activeClients = [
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

let configFetchedAt = 0;

export async function refreshRemoteExtractorConfig(force = false) {
  if (!force && Date.now() - configFetchedAt < CONFIG_TTL_MS) return;
  try {
    const resp = await fetchWithTimeout(
      `${REMOTE_CONFIG_URL}?t=${Math.floor(Date.now() / 600000)}`,
      { credentials: "omit" },
      3500
    );
    if (!resp.ok) return;
    const cfg = await resp.json();
    if (cfg?.visionOs?.clientVersion) {
      activeVisionOs = { ...activeVisionOs, ...cfg.visionOs };
    }
    if (Array.isArray(cfg?.clients) && cfg.clients.length > 0) {
      activeClients = cfg.clients;
    }
    configFetchedAt = Date.now();
  } catch {
    // Keep built-in defaults if offline
  }
}

function parseAttrMap(line) {
  const attrs = {};
  const re = /([A-Z0-9-]+)=("([^"]*)"|([^,]*))/g;
  let m;
  while ((m = re.exec(line)) !== null) {
    attrs[m[1]] = m[3] !== undefined ? m[3] : m[4];
  }
  return attrs;
}

function parseHlsMaster(masterText) {
  const lines = String(masterText || "").split(/\r?\n/);
  const audioGroups = {};
  const variants = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (line.startsWith("#EXT-X-MEDIA:")) {
      const attrs = parseAttrMap(line.slice("#EXT-X-MEDIA:".length));
      if (attrs.TYPE === "AUDIO" && attrs["GROUP-ID"] && attrs.URI) {
        const gid = attrs["GROUP-ID"];
        if (!audioGroups[gid]) audioGroups[gid] = [];
        audioGroups[gid].push({
          uri: attrs.URI,
          name: attrs.NAME || "",
          lang: attrs.LANGUAGE || "",
          isDefault: attrs.DEFAULT === "YES",
          isOriginal: /original/i.test(attrs.NAME || "") && !/dubbed/i.test(attrs.NAME || ""),
          isDubbed: /dubbed/i.test(attrs.NAME || ""),
        });
      }
    } else if (line.startsWith("#EXT-X-STREAM-INF:")) {
      const attrs = parseAttrMap(line.slice("#EXT-X-STREAM-INF:".length));
      let nextUrl = "";
      for (let j = i + 1; j < lines.length; j++) {
        const candidate = lines[j].trim();
        if (!candidate) continue;
        if (!candidate.startsWith("#")) {
          nextUrl = candidate;
          i = j;
        }
        break;
      }
      if (!nextUrl) continue;
      const resMatch = (attrs.RESOLUTION || "").match(/^(\d+)x(\d+)$/);
      variants.push({
        url: nextUrl,
        width: resMatch ? Number(resMatch[1]) : 0,
        height: resMatch ? Number(resMatch[2]) : 0,
        bandwidth: Number(attrs.BANDWIDTH || 0),
        codecs: attrs.CODECS || "",
        audioGroup: attrs.AUDIO || "",
        fps: Number(attrs["FRAME-RATE"] || 0),
      });
    }
  }

  const hlsAudios = {};
  for (const [gid, tracks] of Object.entries(audioGroups)) {
    tracks.sort((a, b) => {
      if (b.isOriginal !== a.isOriginal) return b.isOriginal ? 1 : -1;
      if (b.isDefault !== a.isDefault) return b.isDefault ? 1 : -1;
      if (a.isDubbed !== b.isDubbed) return a.isDubbed ? 1 : -1;
      return 0;
    });
    if (tracks[0]?.uri) hlsAudios[gid] = tracks[0].uri;
  }

  return { variants, hlsAudios };
}

async function resolveVisionOs(vid) {
  let visitorData = "";
  try {
    const wr = await fetchWithTimeout(
      `https://www.youtube.com/watch?v=${vid}`,
      { credentials: "include" },
      6500
    );
    if (wr.ok) {
      const html = await wr.text();
      const vm = html.match(/"visitorData"\s*:\s*"([^"]+)"/);
      if (vm) visitorData = vm[1];
    }
  } catch {
    // Proceed even if watch HTML fetch fails
  }

  const headers = {
    "Content-Type": "application/json",
    "X-Youtube-Client-Name": String(activeVisionOs.clientNameHeader || "101"),
    "X-Youtube-Client-Version": activeVisionOs.clientVersion,
  };
  if (visitorData) headers["X-Goog-Visitor-Id"] = visitorData;

  const resp = await fetchWithTimeout(
    "https://www.youtube.com/youtubei/v1/player?prettyPrint=false",
    {
      method: "POST",
      credentials: "include",
      headers,
      body: JSON.stringify({
        context: {
          client: {
            clientName: activeVisionOs.clientName,
            clientVersion: activeVisionOs.clientVersion,
            deviceMake: activeVisionOs.deviceMake,
            deviceModel: activeVisionOs.deviceModel,
            userAgent: activeVisionOs.userAgent,
            osName: activeVisionOs.osName,
            osVersion: activeVisionOs.osVersion,
            hl: "en",
            timeZone: "UTC",
            utcOffsetMinutes: 0,
          },
        },
        videoId: vid,
        playbackContext: {
          contentPlaybackContext: { html5Preference: "HTML5_PREF_WANTS" },
        },
        contentCheckOk: true,
        racyCheckOk: true,
      }),
    },
    7500
  );
  if (!resp.ok) {
    throw new Error(`Innertube VISIONOS returned HTTP ${resp.status}`);
  }
  const data = await resp.json();
  const status = data?.playabilityStatus?.status;
  const sd = data?.streamingData;
  if (status !== "OK" || (!sd?.hlsManifestUrl && !(sd?.adaptiveFormats || []).some((f) => f.url))) {
    throw new Error(data?.playabilityStatus?.reason || `Playability status: ${status || "UNKNOWN"}`);
  }

  let hlsVariants = [];
  let hlsAudios = {};
  if (sd?.hlsManifestUrl) {
    const masterResp = await fetchWithTimeout(sd.hlsManifestUrl, { credentials: "omit" }, 7500);
    if (masterResp.ok) {
      const parsed = parseHlsMaster(await masterResp.text());
      hlsVariants = parsed.variants;
      hlsAudios = parsed.hlsAudios;
    }
  }

  const adaptive = (sd?.adaptiveFormats || []).filter((f) => Boolean(f.url));
  const muxed = (sd?.formats || []).filter((f) => Boolean(f.url));
  if (hlsVariants.length === 0 && adaptive.length === 0 && muxed.length === 0) {
    throw new Error("No playable streams found in VISIONOS response.");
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
    clientUsed: hlsVariants.length > 0 ? "VISIONOS-HLS" : "VISIONOS",
    hlsManifestUrl: sd?.hlsManifestUrl || "",
    hlsVariants,
    hlsAudios,
    muxedFormats: muxed,
    adaptiveFormats: adaptive,
  };
}

export async function resolveVideoInfo(videoIdOrUrl) {
  const vid = extractYoutubeId(videoIdOrUrl);
  if (!vid) throw new Error("Invalid YouTube video ID or URL.");

  await refreshRemoteExtractorConfig(false);

  let lastReason = "Failed to fetch YouTube stream metadata.";
  try {
    return await resolveVisionOs(vid);
  } catch (visionErr) {
    lastReason = visionErr?.message || String(visionErr);
    // Force-refresh remote extractor config once in case client version changed
    await refreshRemoteExtractorConfig(true);
    try {
      return await resolveVisionOs(vid);
    } catch (retryErr) {
      lastReason = retryErr?.message || lastReason;
    }
  }

  const androidFallback = activeClients.find((c) => c.name === "ANDROID") || activeClients[0];
  const attempts = [
    ...activeClients.map((p) => ({
      preset: p,
      host: "https://youtubei.googleapis.com",
      credentials: "omit",
    })),
    ...(androidFallback
      ? [
          {
            preset: androidFallback,
            host: "https://www.youtube.com",
            credentials: "include",
          },
        ]
      : []),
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
        hlsManifestUrl: "",
        hlsVariants: [],
        hlsAudios: {},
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
  const effRes = (f) => Math.min(f.width || f.height || 0, f.height || 0);

  // Prefer HLS streams from VISIONOS (zero 12MB 403 block, supports up to 4K & full-length MP3)
  const hlsVariants = playerData.hlsVariants || [];
  const hlsAudios = playerData.hlsAudios || {};
  if (hlsVariants.length > 0) {
    const audioOrder = ["234", "233"];
    let bestHlsAudio = null;
    for (const gid of audioOrder) {
      if (hlsAudios[gid]) {
        bestHlsAudio = hlsAudios[gid];
        break;
      }
    }
    if (!bestHlsAudio) bestHlsAudio = Object.values(hlsAudios)[0] || null;

    if (mode === "audio_only" && bestHlsAudio) {
      return {
        mode,
        isHls: true,
        hlsVideoUrl: null,
        hlsAudioUrl: bestHlsAudio,
        videoStream: null,
        audioStream: { mimeType: "audio/aac (HLS)" },
        ext: "mp3",
      };
    }

    const matching = hlsVariants
      .filter((v) => effRes(v) > 0 && effRes(v) <= maxHeight)
      .sort((a, b) => {
        if (effRes(b) !== effRes(a)) return effRes(b) - effRes(a);
        const aHiAudio = a.audioGroup === "234" ? 1 : 0;
        const bHiAudio = b.audioGroup === "234" ? 1 : 0;
        if (bHiAudio !== aHiAudio) return bHiAudio - aHiAudio;
        const aAvc = String(a.codecs || "").includes("avc1") ? 1 : 0;
        const bAvc = String(b.codecs || "").includes("avc1") ? 1 : 0;
        if (bAvc !== aAvc) return bAvc - aAvc;
        return (b.bandwidth || 0) - (a.bandwidth || 0);
      });

    const fallbackLow = [...hlsVariants]
      .filter((v) => effRes(v) > 0)
      .sort((a, b) => effRes(a) - effRes(b));
    const chosen = matching[0] || fallbackLow[0] || null;

    if (chosen) {
      const matchedAudio = hlsAudios[chosen.audioGroup] || bestHlsAudio;
      if (mode === "video_only") {
        return {
          mode,
          isHls: true,
          hlsVideoUrl: chosen.url,
          hlsAudioUrl: null,
          videoStream: { height: chosen.height, mimeType: chosen.codecs || "hls/video" },
          audioStream: null,
          ext: "mp4",
        };
      }
      if (mode === "video_audio" && matchedAudio) {
        return {
          mode,
          isHls: true,
          hlsVideoUrl: chosen.url,
          hlsAudioUrl: matchedAudio,
          videoStream: { height: chosen.height, mimeType: chosen.codecs || "hls/video" },
          audioStream: { mimeType: `audio/aac (HLS-${chosen.audioGroup || "auto"})` },
          ext: "mp4",
        };
      }
    }
  }

  const adaptive = playerData.adaptiveFormats || [];
  const muxed = playerData.muxedFormats || [];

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

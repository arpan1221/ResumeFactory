// Service worker: handles queue submission, retry stash, and badge updates.
//
// Message contract (sent from popup or sidepanel):
//   { type: 'queue', payload: { url, page_html, ...hints } }
//   { type: 'list',  limit?: number }
//   { type: 'get',   id: string }
//   { type: 'flush' }
//
// All return { ok: bool, data? | error? }.

import { getSettings } from "./settings.js";

const STASH_KEY = "rf_pending_stash";
const POLL_ALARM = "rf_poll_queue";

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create(POLL_ALARM, { periodInMinutes: 1 });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === POLL_ALARM) {
    flushStash().catch((e) => console.warn("flushStash:", e));
    refreshBadge().catch((e) => console.warn("refreshBadge:", e));
  }
});

chrome.action.onClicked.addListener(() => {
  // The popup handles clicks; this only fires if there is no popup,
  // which happens when the user opens the side panel via shortcut.
  chrome.sidePanel.open({ windowId: chrome.windows.WINDOW_ID_CURRENT }).catch(() => {});
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    try {
      if (msg?.type === "queue") {
        const data = await postQueue(msg.payload);
        sendResponse({ ok: true, data });
      } else if (msg?.type === "list") {
        const data = await getList(msg.limit ?? 50);
        sendResponse({ ok: true, data });
      } else if (msg?.type === "get") {
        const data = await getJob(msg.id);
        sendResponse({ ok: true, data });
      } else if (msg?.type === "flush") {
        const data = await postFlush();
        sendResponse({ ok: true, data });
      } else if (msg?.type === "artifact") {
        const data = await fetchArtifact(msg.id, msg.filename);
        sendResponse({ ok: true, data });
      } else {
        sendResponse({ ok: false, error: `unknown message type: ${msg?.type}` });
      }
    } catch (err) {
      sendResponse({ ok: false, error: err?.message || String(err) });
    }
  })();
  return true; // keep the channel open for async sendResponse
});

async function api(path, init = {}) {
  const { serverUrl, apiKey } = await getSettings();
  if (!serverUrl || !apiKey) {
    throw new Error("Server URL or API key not set. Open the extension options page.");
  }
  const headers = {
    "content-type": "application/json",
    authorization: `Bearer ${apiKey}`,
    ...(init.headers || {}),
  };
  const resp = await fetch(`${serverUrl.replace(/\/$/, "")}${path}`, { ...init, headers });
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`HTTP ${resp.status}: ${text.slice(0, 200)}`);
  }
  return resp.json();
}

async function postQueue(payload) {
  try {
    return await api("/queue", { method: "POST", body: JSON.stringify(payload) });
  } catch (err) {
    // Network/auth failure → stash for later
    if (/fetch|network|Failed/i.test(err.message)) {
      await stashForRetry(payload);
      throw new Error("Network down; saved locally. Will retry when online.");
    }
    throw err;
  }
}

async function getList(limit) {
  return api(`/queue?limit=${limit}`);
}

async function getJob(id) {
  return api(`/queue/${encodeURIComponent(id)}`);
}

async function postFlush() {
  return api("/queue/flush", { method: "POST" });
}

async function fetchArtifact(id, filename) {
  // Browser tab navigations can't carry the Bearer header, so fetch the
  // bytes here (the extension can) and hand back a data: URL the caller
  // can open in a new tab.
  const { serverUrl, apiKey } = await getSettings();
  if (!serverUrl || !apiKey) throw new Error("Server URL or API key not set.");
  const resp = await fetch(
    `${serverUrl.replace(/\/$/, "")}/jobs/${encodeURIComponent(id)}/${encodeURIComponent(filename)}`,
    { headers: { authorization: `Bearer ${apiKey}` } },
  );
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(`HTTP ${resp.status}: ${text.slice(0, 200)}`);
  }
  const blob = await resp.blob();
  // Service workers can't create object URLs, so encode as data URL.
  // Chunk the byte->string conversion: spreading 60k+ args into
  // String.fromCharCode overflows the call stack ("Maximum call stack
  // size exceeded" on multi-KB PDFs).
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  const CHUNK = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
  }
  const b64 = btoa(binary);
  return { dataUrl: `data:${blob.type || "application/octet-stream"};base64,${b64}`, size: buf.byteLength };
}

async function stashForRetry(payload) {
  const { [STASH_KEY]: stash = [] } = await chrome.storage.local.get(STASH_KEY);
  stash.push({ at: Date.now(), payload });
  await chrome.storage.local.set({ [STASH_KEY]: stash });
  setBadge("!", "#d97706");
}

async function flushStash() {
  const { [STASH_KEY]: stash = [] } = await chrome.storage.local.get(STASH_KEY);
  if (!stash.length) return;
  const remaining = [];
  for (const entry of stash) {
    try {
      await api("/queue", { method: "POST", body: JSON.stringify(entry.payload) });
    } catch {
      remaining.push(entry);
    }
  }
  await chrome.storage.local.set({ [STASH_KEY]: remaining });
}

async function refreshBadge() {
  try {
    const jobs = await getList(50);
    const pending = jobs.filter((j) => j.status === "pending" || j.status === "batched").length;
    const done = jobs.filter((j) => j.status === "complete").length;
    if (pending > 0) setBadge(String(pending), "#2563eb");
    else if (done > 0) setBadge("", "#16a34a");
    else setBadge("", "#888");
  } catch {
    // Don't churn the badge on errors; the stash badge takes priority.
  }
}

function setBadge(text, color) {
  chrome.action.setBadgeText({ text });
  if (color) chrome.action.setBadgeBackgroundColor({ color });
}

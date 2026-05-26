// Live run view: connects to /jobs/<id>/events via fetch+ReadableStream
// (EventSource cannot carry the Bearer header). Renders each event as it
// arrives. Ends after `complete` or `failed`.

import { getSettings } from "./settings.js";

const params = new URLSearchParams(location.search);
const jobId = params.get("id");
const $ = (id) => document.getElementById(id);

if (!jobId) {
  showError("Missing ?id=<job_id> query param.");
} else {
  $("title").textContent = `Run · ${jobId.slice(0, 8)}…`;
  start(jobId).catch((e) => showError(e.message || String(e)));
}

let startTs = null;
let elapsedTimer = null;

async function start(id) {
  const { serverUrl, apiKey } = await getSettings();
  if (!serverUrl || !apiKey) {
    showError("Server URL or API key not set. Open the extension options page.");
    return;
  }
  const url = `${serverUrl.replace(/\/$/, "")}/jobs/${encodeURIComponent(id)}/events`;
  const resp = await fetch(url, {
    headers: { authorization: `Bearer ${apiKey}`, accept: "text/event-stream" },
  });
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  if (!resp.body) throw new Error("No response body (server closed connection)");

  startElapsed();
  await consumeSSE(resp.body, handleEvent);
  stopElapsed();
}

async function consumeSSE(stream, onEvent) {
  const reader = stream.getReader();
  const dec = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) !== -1) {
      const frame = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      for (const line of frame.split("\n")) {
        if (line.startsWith("data: ")) {
          try {
            onEvent(JSON.parse(line.slice(6)));
          } catch (e) {
            console.warn("bad SSE frame:", line, e);
          }
        }
      }
    }
  }
}

function handleEvent(ev) {
  if (ev.stage === "heartbeat") return;

  if (startTs == null) startTs = ev.ts;

  const li = document.createElement("li");
  li.className = "ev";
  const rel = ((ev.ts - startTs) || 0).toFixed(1);
  const data = formatData(ev);
  li.innerHTML = `
    <div class="ts">+${rel}s</div>
    <div class="stage ${cssClass(ev.stage)}">${escape(ev.stage)}</div>
    <div>
      <div class="msg">${escape(ev.message || "")}</div>
      ${data ? `<div class="data">${data}</div>` : ""}
    </div>
  `;
  $("events").appendChild(li);
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });

  if (ev.stage === "classify_done") {
    $("title").textContent = `${ev.role_title || "(role)"} @ ${ev.company || "(co)"}`;
    $("meta").textContent = `archetype=${ev.archetype} · confidence=${ev.confidence?.toFixed(2)}`;
  }

  if (ev.stage === "complete") {
    setDot("done");
    showArtifacts(ev.job_id);
  } else if (ev.stage === "failed") {
    setDot("err");
    showError(ev.message || "failed");
  } else {
    setDot("");
  }
}

function formatData(ev) {
  const skip = new Set(["ts", "job_id", "stage", "message"]);
  const entries = Object.entries(ev).filter(([k, v]) => !skip.has(k) && v != null && v !== "");
  if (!entries.length) return "";
  return entries
    .map(([k, v]) => {
      const display = Array.isArray(v) ? v.join(", ") : String(v);
      return `<code>${escape(k)}=${escape(display)}</code>`;
    })
    .join(" ");
}

async function showArtifacts(id) {
  const div = $("artifacts");
  div.hidden = false;
  for (const [label, file] of [
    ["resume.pdf", "resume.pdf"],
    ["cover.pdf", "cover_letter.pdf"],
    ["bundle.zip", "bundle.zip"],
    ["answers.json", "answers.json"],
  ]) {
    const a = document.createElement("a");
    a.textContent = label;
    a.href = "#";
    a.addEventListener("click", async (e) => {
      e.preventDefault();
      const resp = await sendMessage({ type: "artifact", id, filename: file });
      if (!resp.ok) {
        showError(`Could not open ${file}: ${resp.error}`);
        return;
      }
      chrome.tabs.create({ url: resp.data.dataUrl });
    });
    div.appendChild(a);
  }
}

function sendMessage(msg) {
  return new Promise((res) => chrome.runtime.sendMessage(msg, res));
}

function setDot(klass) {
  $("dot").className = `dot ${klass}`;
}

function startElapsed() {
  const t0 = Date.now();
  elapsedTimer = setInterval(() => {
    $("elapsed").textContent = `${Math.floor((Date.now() - t0) / 1000)}s`;
  }, 1000);
}

function stopElapsed() {
  if (elapsedTimer) clearInterval(elapsedTimer);
}

function showError(text) {
  const el = $("error");
  el.textContent = text;
  el.hidden = false;
  setDot("err");
}

function cssClass(stage) {
  return stage.replace(/_done$/, "").replace(/[^a-z_]/g, "");
}

function escape(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

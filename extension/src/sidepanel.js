// Side panel inbox: lists recent queue jobs and links to artifacts.

import { getSettings } from "./settings.js";

const $ = (id) => document.getElementById(id);

$("refresh").addEventListener("click", refresh);
$("flush").addEventListener("click", flushNow);
refresh();
setInterval(refresh, 15_000);

async function refresh() {
  hide("error");
  try {
    const { data, error, ok } = await sendMessage({ type: "list", limit: 50 });
    if (!ok) throw new Error(error);
    render(data);
  } catch (err) {
    showError(err.message);
  }
}

async function flushNow() {
  hide("error");
  $("flush").disabled = true;
  try {
    const resp = await sendMessage({ type: "flush" });
    if (!resp.ok) throw new Error(resp.error);
    await refresh();
  } catch (err) {
    showError(err.message);
  } finally {
    $("flush").disabled = false;
  }
}

function render(jobs) {
  const list = $("list");
  list.innerHTML = "";
  if (!jobs.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No jobs yet. Visit a JD page and click Queue.";
    list.appendChild(empty);
    return;
  }
  for (const job of jobs) {
    list.appendChild(renderRow(job));
  }
}

function renderRow(job) {
  const li = document.createElement("li");
  li.className = `row status-${job.status}`;
  const title = job.role_title || "(role unknown)";
  const co = job.company || "(company unknown)";
  const ats = job.ats_score != null ? ` · ATS ${job.ats_score}` : "";
  const quality = job.quality ? ` · ${job.quality}` : "";
  li.innerHTML = `
    <div class="row-top">
      <span class="title">${escape(title)}</span>
      <span class="badge ${job.status}">${job.status}</span>
    </div>
    <div class="row-meta">
      <span>${escape(co)}${ats}${quality}</span>
    </div>
    <div class="row-actions">
      <a class="link" target="_blank" rel="noopener" data-action="pdf" data-id="${job.id}">resume.pdf</a>
      <a class="link" target="_blank" rel="noopener" data-action="cover" data-id="${job.id}">cover.pdf</a>
      <a class="link" target="_blank" rel="noopener" data-action="bundle" data-id="${job.id}">bundle.zip</a>
      ${job.url ? `<a class="link" target="_blank" rel="noopener" href="${escape(job.url)}">JD source</a>` : ""}
    </div>
  `;
  li.querySelectorAll(".link[data-action]").forEach((a) => {
    a.addEventListener("click", (e) => openArtifact(e, a.dataset.action, a.dataset.id));
  });
  return li;
}

async function openArtifact(e, kind, id) {
  e.preventDefault();
  const { serverUrl } = await getSettings();
  // The server exposes artifacts under /jobs/<id>/<file>. URLs here mirror
  // the structure persist.py writes; the server doesn't currently serve
  // them, so this opens whatever static path you've wired up. For now,
  // we just open the queue detail endpoint so the user gets at least JSON.
  const map = { pdf: "resume.pdf", cover: "cover_letter.pdf", bundle: "bundle.zip" };
  const url = `${serverUrl.replace(/\/$/, "")}/jobs/${id}/${map[kind] || "resume.pdf"}`;
  chrome.tabs.create({ url });
}

function sendMessage(msg) {
  return new Promise((res) => chrome.runtime.sendMessage(msg, res));
}

function escape(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function showError(text) {
  const el = $("error");
  el.textContent = text;
  el.hidden = false;
}

function hide(id) {
  $(id).hidden = true;
}

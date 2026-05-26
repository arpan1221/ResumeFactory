import { getSettings, setSettings } from "./settings.js";

const $ = (id) => document.getElementById(id);

load();

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await setSettings({
    serverUrl: $("serverUrl").value.trim(),
    apiKey: $("apiKey").value.trim(),
    notifyOnComplete: $("notifyOnComplete").checked,
  });
  flash("saved");
});

$("test").addEventListener("click", async () => {
  const out = $("test-result");
  out.hidden = false;
  out.textContent = "Testing…";
  try {
    const { serverUrl, apiKey } = await getSettings();
    if (!serverUrl || !apiKey) {
      throw new Error("Save your settings first.");
    }
    const resp = await fetch(`${serverUrl.replace(/\/$/, "")}/metadata`, {
      headers: { authorization: `Bearer ${apiKey}` },
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    out.textContent = `OK. Server reports: ${JSON.stringify(data)}`;
    out.className = "ok";
  } catch (err) {
    out.textContent = `Failed: ${err.message}`;
    out.className = "error";
  }
});

async function load() {
  const s = await getSettings();
  $("serverUrl").value = s.serverUrl;
  $("apiKey").value = s.apiKey;
  $("notifyOnComplete").checked = s.notifyOnComplete;
}

function flash(id) {
  const el = $(id);
  el.hidden = false;
  setTimeout(() => (el.hidden = true), 1500);
}

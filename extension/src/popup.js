// Popup: extract the active tab's HTML and POST to /queue.

const $ = (id) => document.getElementById(id);

$("queue-btn").addEventListener("click", queueClicked);
$("open-options").addEventListener("click", (e) => {
  e.preventDefault();
  chrome.runtime.openOptionsPage();
});
$("open-panel").addEventListener("click", (e) => {
  e.preventDefault();
  chrome.sidePanel.open({ windowId: chrome.windows.WINDOW_ID_CURRENT });
  window.close();
});

async function queueClicked() {
  hide("error");
  hide("status");
  const btn = $("queue-btn");
  btn.disabled = true;
  btn.textContent = "Queueing…";
  try {
    const tab = await activeTab();
    const html = await extractHtml(tab.id);
    const payload = {
      url: tab.url,
      page_html: html,
      notes: $("notes").value || null,
      priority: $("priority").checked,
    };
    const resp = await sendMessage({ type: "queue", payload });
    if (!resp.ok) throw new Error(resp.error);
    showStatus(formatStatus(resp.data));
  } catch (err) {
    showError(err.message || String(err));
  } finally {
    btn.disabled = false;
    btn.textContent = "Queue this JD";
  }
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) throw new Error("No active tab.");
  if (tab.url?.startsWith("chrome://")) {
    throw new Error("Cannot read chrome:// pages. Open a real JD page first.");
  }
  return tab;
}

async function extractHtml(tabId) {
  const [{ result } = {}] = await chrome.scripting.executeScript({
    target: { tabId },
    files: ["src/content.js"],
  });
  if (!result) throw new Error("Could not read page content.");
  return result;
}

function sendMessage(msg) {
  return new Promise((res) => chrome.runtime.sendMessage(msg, res));
}

function formatStatus(d) {
  if (d.duplicate_of) {
    return `Already queued (job ${d.job_id.slice(0, 8)}). Status: ${d.status}.`;
  }
  if (d.batch_eta_s != null && d.batch_eta_s > 0) {
    const mins = Math.ceil(d.batch_eta_s / 60);
    return `Queued. Next batch flush in ~${mins} min.`;
  }
  return `Queued as ${d.status}.`;
}

function showStatus(text) {
  const el = $("status");
  el.textContent = text;
  el.hidden = false;
}

function showError(text) {
  const el = $("error");
  el.textContent = text;
  el.hidden = false;
}

function hide(id) {
  $(id).hidden = true;
}

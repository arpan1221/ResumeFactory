// Shared settings accessor. Settings live in chrome.storage.sync so they
// follow the user across machines if signed into Chrome.

const KEYS = ["serverUrl", "apiKey", "notifyOnComplete"];
const DEFAULTS = {
  serverUrl: "http://127.0.0.1:8000",
  apiKey: "",
  notifyOnComplete: true,
};

export async function getSettings() {
  const stored = await chrome.storage.sync.get(KEYS);
  return { ...DEFAULTS, ...stored };
}

export async function setSettings(partial) {
  const clean = Object.fromEntries(
    Object.entries(partial).filter(([k]) => KEYS.includes(k)),
  );
  await chrome.storage.sync.set(clean);
}

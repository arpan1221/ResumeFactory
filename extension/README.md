# Resume Factory — Chrome extension

Minimum-viable Chrome MV3 extension that lets you queue a JD from any web page
into a running Resume Factory server. Side panel shows the inbox of recent
jobs; click an artifact link to open the resume PDF / cover letter / bundle.

## Install (developer / unpacked)

1. Make sure your server is running and reachable (e.g. `make dev` at
   `http://127.0.0.1:8000`, or a deployed URL).
2. Open `chrome://extensions`, toggle **Developer mode**, click
   **Load unpacked**, select this `extension/` directory.
3. Pin the Resume Factory icon to the toolbar.
4. Right-click the icon → **Options**. Set:
   - **Server URL** (e.g. `http://127.0.0.1:8000`)
   - **API key** — the value of `RESUME_FACTORY_KEY` from your `.env`.
   Click **Test connection** to verify.

## Use

- On any JD page (LinkedIn, careers site, etc.), click the extension icon.
- Add optional notes ("Heard via referral; team is 8.")
- Check **Priority** to bypass batching and run synchronously (small extra cost).
- Click **Queue this JD**. The popup confirms with the ETA for the next batch flush.

Open the side panel via the **Inbox** link in the popup or the browser's side
panel button. It auto-refreshes every 15s. Each row shows status, ATS score,
and quick links to the resume PDF, cover letter, and bundle.

## Permissions explained

- `storage` — saves your server URL + API key (sync) and the offline retry stash (local).
- `activeTab` + `scripting` — reads `document.documentElement.outerHTML` from the current tab once you click Queue.
- `sidePanel` — the inbox view.
- `alarms` — periodic poll for status updates and stash flushing.
- `notifications` — surfaces completion (not yet wired; reserved).
- `host_permissions: ["<all_urls>"]` — fetches against your server URL plus
  reads any JD page. Tighten to your server origin if you prefer.

## Icons

Placeholder PNGs ship in `icons/`. Replace with your own at any time; keep the
filenames `icon-16.png`, `icon-48.png`, `icon-128.png`.

## Limitations (today)

- The server's `/jobs/<id>/<file>` static-artifact endpoint is not yet wired in
  `app/api/routes.py`. Artifact links in the side panel will 404 until that's
  added — until then, fetch artifacts directly from the `outputs/` directory or
  the `bundle.zip` URL returned by `GET /queue/<id>`.
- No badge notifications on completion yet — alarm-driven badge update only
  shows pending count.

These are the obvious next-up tasks; both are minor.

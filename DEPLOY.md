# Running claude-monitor on a host

The default setup is local: the extension posts to `http://localhost:8765` on the same
machine. That stays the recommended way to use the project.

This guide is for the other case: you want the dashboard (and tools like the
NectarWidget desktop widget) to read your usage from a phone, a laptop, or another
machine. The server only **receives** data (the browser extension pushes it), so it
never needs to reach claude.ai itself and can run on any cheap or free host.

```
claude.ai tab (per profile) --POST /report-->  server  --GET /export/all-->  dashboard / widget
```

Nothing here is required for local use, and nothing changes for existing installs:
with no environment variables the server still binds `127.0.0.1:8765`, needs no
token, and only accepts `localhost`/`127.0.0.1`.

---

## Contents

1. [What hosting changes](#1-what-hosting-changes)
2. [Security model](#2-security-model)
3. [Option A: PythonAnywhere (free, no credit card)](#3-option-a-pythonanywhere-free-no-credit-card)
4. [Option B: your own PC or Pi behind Cloudflare Tunnel](#4-option-b-your-own-pc-or-pi-behind-cloudflare-tunnel)
5. [Option C: a VPS or home server with systemd + Caddy](#5-option-c-a-vps-or-home-server-with-systemd--caddy)
6. [Configure the extension](#6-configure-the-extension)
7. [Configure the widget or another client](#7-configure-the-widget-or-another-client)
8. [Verify with curl](#8-verify-with-curl)
9. [Updating, backup, token rotation](#9-updating-backup-token-rotation)
10. [Troubleshooting](#10-troubleshooting)
11. [Limits worth knowing](#11-limits-worth-knowing)

---

## 1. What hosting changes

| Area | Before (local) | Hosted |
|---|---|---|
| Bind address | hard-coded `localhost:8765` | `CM_HOST` (default `127.0.0.1`), `CM_PORT` (default `8765`) |
| Data folder | next to `server.py` | `CM_DATA_DIR` (point it at persistent storage) |
| Auth | none | shared token in `CM_TOKEN` |
| Host allow-list | localhost only | extra hosts via `CM_ALLOWED_HOSTS` (`*` = any host, token still required) |
| Public mode without a token | n/a | **fails closed**: the built-in server refuses to start, WSGI answers 401 to everything |
| Concurrency | single-threaded `TCPServer` | `ThreadingHTTPServer` + a lock around every read-modify-write |
| Deployment | `python3 server.py` | the same file, plus `server.application` for WSGI hosts (PythonAnywhere, gunicorn, uwsgi) |
| CORS | `Content-Type` only | also `X-Monitor-Token` and `Authorization`, and GET is allowed |
| Extension | URL hard-coded | server URL and token set in the popup, per Chrome profile |

Two small additions help with a hosted server:

- `GET /health` returns `{"ok": true, "service": "claude-monitor"}` and requires the
  token like every other route, so the popup's **Test connection** button and the
  curl checks below can tell "wrong token" (401) from "wrong Host" (403).
- Every response carries `Cache-Control: no-store` and `Referrer-Policy: no-referrer`,
  so a proxy or a shared browser does not keep your chat history.

The token is accepted in four places:

| Where | Use it for |
|---|---|
| `X-Monitor-Token: <token>` header | the extension, the widget, scripts (preferred) |
| `Authorization: Bearer <token>` | any HTTP client that already speaks bearer tokens |
| `?token=<token>` query parameter | opening the dashboard in a browser, clients that can only be given a URL. It is swapped for a cookie and the redirect drops it from the URL |
| `cm_token` cookie | set once by the line above (HttpOnly, SameSite=Strict, Secure on https, 1 year) |

---

## 2. Security model

- **A token is mandatory off-loopback.** With `CM_ALLOWED_HOSTS` set (or a
  non-loopback `CM_HOST`), `python3 server.py` exits with an error instead of
  serving without a token. Under WSGI it cannot exit, so every request gets 401.
- **Host allow-list.** Requests whose `Host` header is not in
  `CM_ALLOWED_HOSTS` + `localhost:PORT`/`127.0.0.1:PORT` are rejected with 403.
  That blocks DNS-rebinding pages from reaching a loopback server.
- **Origin allow-list.** Browser requests must come from the dashboard's own origin
  or from a `chrome-extension://` origin, so other websites cannot post to
  `/report` or read `/export/all` even from the same machine.
- **Constant-time token comparison** (`hmac.compare_digest`), token length capped.
- **What is stored on the host:** chat titles, chat text, token counts, usage
  numbers and file metadata. Treat the host and its backups as sensitive; a shared
  PythonAnywhere account or a VPS root password is not enough protection on its own.
- **The token is a password.** Do not commit it, paste it in a screenshot, or put it
  in a public URL. Rotate it if it leaks (section 9).

---

## 3. Option A: PythonAnywhere (free, no credit card)

A free account gives you one web app at `YOURUSERNAME.pythonanywhere.com` (https
included), 512 MB of disk, one worker, and 100 CPU-seconds per day. The web app has
to be extended with a button on the Web tab about once a month, or it is disabled
until you do. Check
[the current free-tier limits](https://help.pythonanywhere.com/pages/FreeAccountsFeatures/)
before you rely on it.

### 3.1 Upload the project

1. Create a free **Beginner** account at [pythonanywhere.com](https://www.pythonanywhere.com/).
2. Open a **Bash console** (Dashboard -> Consoles -> Bash) and run:

   ```bash
   git clone https://github.com/YOURNAME/claude-monitor.git ~/claude-monitor
   ```

   If you do not have the project in git, upload a zip with the **Files** tab and
   unzip it there, so that `~/claude-monitor/server/server.py` exists.

### 3.2 Create the web app

1. **Web** tab -> **Add a new web app**.
2. Choose **Manual configuration** (not a framework), then any Python 3.x.
3. PythonAnywhere creates a WSGI file and shows a link to it; open that link.

### 3.3 Put the server behind WSGI

Replace the whole content of the WSGI configuration file with
[`deploy/pythonanywhere_wsgi.py`](./deploy/pythonanywhere_wsgi.py) and edit the
four values at the top:

```python
PROJECT = "/home/YOURUSERNAME/claude-monitor/server"
os.environ["CM_DATA_DIR"] = "/home/YOURUSERNAME/claude-monitor-data"
os.environ["CM_ALLOWED_HOSTS"] = "YOURUSERNAME.pythonanywhere.com"
os.environ["CM_TOKEN"] = "PASTE-A-LONG-RANDOM-STRING-HERE"
```

Generate the token on your own machine (or in the Bash console) with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Keep `CM_DATA_DIR` **outside** the code folder. It is your only copy of the
database, and replacing the project folder must never delete it. The folder is
created automatically on the first report.

> Note the exact host: `YOURUSERNAME.pythonanywhere.com`, with no `https://` and no
> trailing slash. The check compares the raw `Host` header from the request.

### 3.4 Reload and log in once

1. **Web** tab -> **Reload**.
2. Open `https://YOURUSERNAME.pythonanywhere.com/?token=YOUR_TOKEN` once.
   The server stores a cookie, redirects to `/`, and from then on the plain URL
   works in that browser.
3. You should see the dashboard. It is empty until the extension reports something.

### 3.5 If the dashboard shows an error

The **Web** tab has an **Error log**. A syntax or import error there is usually a
wrong `PROJECT` path or a missing `server.py`. Fix the path and press **Reload**
again; the running app does not pick up code changes until you reload.

---

## 4. Option B: your own PC or Pi behind Cloudflare Tunnel

Good when you have an always-on machine at home and no domain.

1. Install [`cloudflared`](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).
2. Start the server with a token and an open host allow-list, because the tunnel
   forwards whatever public hostname it was given:

   ```bash
   export CM_TOKEN="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
   export CM_ALLOWED_HOSTS="*"
   python3 server/server.py
   ```

   Without `CM_TOKEN` the server refuses to start in this mode. That is deliberate:
   the tunnel makes it reachable from the internet.

3. In a second terminal:

   ```bash
   cloudflared tunnel --url http://localhost:8765
   ```

4. `cloudflared` prints a `https://something.trycloudflare.com` URL. It changes
   every time you restart the tunnel; a stable name needs a domain on Cloudflare
   (domains are not free).
5. Use that URL in the extension popup and in your widget. The machine has to stay
   on; if it sleeps, reports fail (the popup shows the last failure).

---

## 5. Option C: a VPS or home server with systemd + Caddy

The unit and Caddyfile in [`deploy/`](./deploy) are starting points.

1. Copy the project to `/opt/claude-monitor` and create a user for it:
   `sudo useradd --system --home /var/lib/claude-monitor --shell /usr/sbin/nologin claude-monitor`
2. Copy `deploy/claude-monitor.service` to `/etc/systemd/system/`, then edit:
   - `CM_ALLOWED_HOSTS` -> your domain, e.g. `monitor.example.com`
   - `CM_TOKEN` -> a long random value (or point `EnvironmentFile=` at a file only
     root can read, and keep the token out of the unit file)
3. Enable and start it:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now claude-monitor
   systemctl status claude-monitor
   ```

4. Put Caddy in front (it handles https for you):

   ```
   monitor.example.com {
       reverse_proxy 127.0.0.1:8765
   }
   ```

   Caddy preserves the `Host` header and sets `X-Forwarded-Proto`, which the server
   uses to mark the login cookie `Secure`.
5. Keep the server bound to `127.0.0.1`; only the proxy should be reachable from
   outside. Do not expose port 8765 directly.

---

## 6. Configure the extension

Do this in **every Chrome profile that has a claude.ai account**.

1. Reload the extension in `chrome://extensions` (version 1.2.0 or newer).
2. Click the extension icon and fill in:
   - **Account name** - your label, e.g. `acc1`.
   - **Server address** - `https://YOURUSERNAME.pythonanywhere.com` (no `/export/all`,
     no trailing slash). A bare host is accepted and https is assumed.
   - **Token** - the same value as `CM_TOKEN`.
3. Press **Save** and accept the permission prompt. The extension only asks once per
   server; `localhost:8765` needs no prompt.
4. Press **Test connection**. It calls `/health` and tells you which side is wrong:
   - green "connection works" - the server and token are fine;
   - 401 - the token does not match `CM_TOKEN`;
   - 403 - the host is not in `CM_ALLOWED_HOSTS`;
   - a network error - the URL is wrong or the server is down.
5. Reports only flow while a `claude.ai` tab is open in that profile. If the last
   report failed, the toolbar icon shows a red **!** and the popup shows the time and
   status of the last attempt.

---

## 7. Configure the widget or another client

Anything that can GET a URL can read the export. Prefer a header:

```bash
curl -H "X-Monitor-Token: YOUR_TOKEN" https://YOURUSERNAME.pythonanywhere.com/export/all
```

If the client can only be given one URL, the query form works too:

```
https://YOURUSERNAME.pythonanywhere.com/export/all?token=YOUR_TOKEN
```

> A token in a URL can end up in proxy logs and shell history. Use the header where
> possible, and rotate the token if the URL was shared.

For the **NectarWidget** desktop widget, set the URL and token in its Claude card
(gear icon), which writes them to `%LOCALAPPDATA%\NectarWidget\prefs.json`:

```json
{
  "claudeMonitorUrl": "https://YOURUSERNAME.pythonanywhere.com/export/all",
  "claudeMonitorToken": "YOUR_TOKEN"
}
```

The widget sends both `X-Monitor-Token` and `Authorization: Bearer`.

---

## 8. Verify with curl

```bash
BASE=https://YOURUSERNAME.pythonanywhere.com
TOKEN=YOUR_TOKEN

# 1. token accepted (200)
curl -sS -o /dev/null -w '%{http_code}\n' -H "X-Monitor-Token: $TOKEN" $BASE/health

# 2. token required (401)
curl -sS -o /dev/null -w '%{http_code}\n' $BASE/health

# 3. what the widget sees
curl -sS -H "X-Monitor-Token: $TOKEN" $BASE/export/all | head -c 400

# 4. the dashboard (302 + Set-Cookie on the first call)
curl -sSI "$BASE/?token=$TOKEN" | head -n 5
```

A report can be simulated too, which is handy to check storage before the extension
is set up:

```bash
curl -sS -H "X-Monitor-Token: $TOKEN" -H "Content-Type: application/json" \
     -d '{"accountLabel":"test","usage":{"sessionUtilization":7}}' \
     $BASE/report
```

Delete the test account from the dashboard afterwards (or by editing
`status.json`) so it does not pollute your numbers.

---

## 9. Updating, backup, token rotation

**Update the code**

1. Replace the project folder (`git pull` on PythonAnywhere, or
   `sudo systemctl restart claude-monitor` on a VPS).
2. On PythonAnywhere press **Reload** on the Web tab; the app keeps running the old
   code until you do.
3. Reload the extension and refresh the claude.ai tabs if the extension changed.
4. Never delete or overwrite `status.json`; it is the only copy of your history.

**Backup**

- PythonAnywhere: **Files** tab -> `~/claude-monitor-data/status.json` -> Download.
- VPS: `sudo cp /var/lib/claude-monitor/status.json ~/status-$(date +%F).json`.

**Restore**: stop the server, put the file back as `status.json`, start it again.

**Rotate the token**

1. Change `CM_TOKEN` (WSGI file, or the systemd unit) and restart/reload.
2. Update every extension popup (Save) and every widget/client URL.
3. Old cookies stop working, so log in again with `/?token=NEW`.

---

## 10. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `401 unauthorized` in the browser | no token, or a different one than `CM_TOKEN` | log in with `/?token=...`, or fix the header |
| `403 forbidden` | the request's `Host` is not in `CM_ALLOWED_HOSTS` | add the exact host (no scheme, no path) |
| Server exits with "Refusing to start without CM_TOKEN" | public mode without a token | set `CM_TOKEN`, or go back to loopback-only |
| Dashboard is empty | no report has arrived yet | open claude.ai in a configured profile; press **Test connection** |
| An account says "no window reported yet" | claude.ai has not sent a usage window for that account yet | leave the tab open; the number appears after the next usage event |
| Extension badge shows **!** | the last report failed | open the popup: it shows 401 / 403 / network |
| PythonAnywhere 502 or a blank error page | import error or wrong path | check the Web tab -> Error log, fix `PROJECT`, Reload |
| Changes have no effect on PythonAnywhere | the app was not reloaded | Web tab -> Reload |
| `Address already in use` locally | another program holds the port | `netstat -ano | findstr :8765`, then set `CM_PORT` elsewhere |

Still stuck? Open the dashboard and the extension popup once, then check the
PythonAnywhere error log or `journalctl -u claude-monitor -n 50` on a VPS. The tests
in `tests/test_server.py` cover auth, host checks, CORS and the cookie flow and can
be run locally with `python3 tests/test_server.py -v`.

---

## 11. Limits worth knowing

- **Free-tier CPU.** Every report loads, merges, and rewrites the whole
  `status.json`. Many accounts with long chat histories mean a bigger file and more
  CPU per report. Watch the CPU meter on the PythonAnywhere Account page for a few
  days; if it is close to the daily limit, report less often or move to a small VPS.
- **One worker.** The free tier runs a single worker, so requests are serialized
  there even though the code is threaded. That is fine for a handful of accounts.
- **The extension is the only source.** A profile that never opens claude.ai never
  reports. There is no server-side polling of claude.ai, by design.
- **Chats are stored on the host.** This is a real copy of your chat titles and
  text. Back it up, do not publish it, and use a token you would not mind rotating.

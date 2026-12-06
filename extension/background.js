const LOG = '[ClaudeMonitor:background]';
const log = (...a) => console.log(LOG, ...a);
const warn = (...a) => console.warn(LOG, ...a);

// Server address and token are set from the popup and stored per Chrome profile.
// The default is the original local setup, so existing installs keep working.
const DEFAULT_SERVER = 'http://localhost:8765';

log('background service worker روشن شد');

/** Keep the last attempt visible: the popup shows it and the badge flags failures,
 *  because a service-worker console is not something a normal user ever opens. */
function remember(result) {
  chrome.storage.local.set({ lastReport: { ...result, at: Date.now() } });
}

function badge(ok) {
  chrome.action.setBadgeText({ text: ok ? '' : '!' });
  if (!ok) chrome.action.setBadgeBackgroundColor({ color: '#b3261e' });
}

function fail(status, detail) {
  warn(detail);
  badge(false);
  remember({ ok: false, status, detail });
}

chrome.runtime.onMessage.addListener((message) => {
  if (message.type !== 'CLAUDE_STATUS') return;

  chrome.storage.local.get(['serverUrl', 'serverToken'], (cfg) => {
    const base = (cfg.serverUrl || DEFAULT_SERVER).replace(/\/+$/, '');
    const headers = { 'Content-Type': 'application/json' };
    if (cfg.serverToken) headers['X-Monitor-Token'] = cfg.serverToken;

    log('پیام CLAUDE_STATUS رسید، در حال ارسال به', base);
    fetch(base + '/report', {
      method: 'POST',
      headers,
      body: JSON.stringify(message.payload)
    })
      .then((res) => {
        if (res.status === 401) {
          fail(401, 'سرور توکن را قبول نکرد (401) — توکن پاپ‌آپ را با CM_TOKEN سرور مقایسه کن');
        } else if (res.status === 403) {
          fail(403, 'سرور این دامنه را قبول نکرد (403) — CM_ALLOWED_HOSTS سرور را چک کن');
        } else if (!res.ok) {
          fail(res.status, `سرور با status ${res.status} جواب داد`);
        } else {
          log('با موفقیت ارسال شد');
          badge(true);
          remember({ ok: true, status: res.status });
        }
      })
      .catch((e) => {
        fail(0, 'اتصال برقرار نشد — آدرس سرور درست است و سرور روشن است؟ ' + e.message);
      });
  });
});

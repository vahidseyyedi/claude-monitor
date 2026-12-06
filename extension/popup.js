const labelInput = document.getElementById('label');
const serverInput = document.getElementById('server');
const tokenInput = document.getElementById('token');
const statusEl = document.getElementById('status');
const lastEl = document.getElementById('last');
const DEFAULT_SERVER = 'http://localhost:8765';

chrome.storage.local.get(['accountLabel', 'serverUrl', 'serverToken', 'lastReport'], (res) => {
  if (res.accountLabel) labelInput.value = res.accountLabel;
  serverInput.value = res.serverUrl || DEFAULT_SERVER;
  if (res.serverToken) tokenInput.value = res.serverToken;
  showLast(res.lastReport);
});

function showLast(report) {
  if (!report) {
    lastEl.textContent = '';
    return;
  }
  const when = new Date(report.at).toLocaleTimeString();
  if (report.ok) {
    lastEl.textContent = 'آخرین ارسال: ' + when + ' — موفق';
    lastEl.style.color = '#2e7d32';
  } else {
    lastEl.textContent = 'آخرین ارسال: ' + when + ' — ناموفق (' + (report.status || 'خطای شبکه') + ')';
    lastEl.style.color = '#b3261e';
  }
}

function setStatus(text, color) {
  statusEl.textContent = text;
  statusEl.style.color = color || '#555';
}

/** Accepts "host", "host:port", "https://host/path"; rejects anything that is not http(s). */
function normalizeServer(raw) {
  let v = raw.trim();
  if (!v) return DEFAULT_SERVER;
  if (v.includes('://') && !/^https?:\/\//i.test(v)) throw new Error('scheme');
  if (!/^https?:\/\//i.test(v)) v = 'https://' + v;
  return new URL(v).origin; // scheme + host + port, never a path
}

/** localhost:8765 is already in the manifest. Any other origin needs a one-time
 *  permission prompt, and chrome.permissions.request must run inside the click
 *  gesture, so it is called directly here (no await before it). */
function withPermission(serverUrl, run) {
  if (serverUrl === DEFAULT_SERVER) {
    run();
    return;
  }
  chrome.permissions.request({ origins: [serverUrl + '/*'] }, (granted) => {
    if (!granted) {
      setStatus('اجازه‌ی دسترسی به سرور داده نشد', '#b3261e');
      return;
    }
    run();
  });
}

document.getElementById('save').addEventListener('click', () => {
  const label = labelInput.value.trim();
  if (!label) {
    setStatus('اسم اکانت را بنویس', '#b3261e');
    return;
  }

  let serverUrl;
  try {
    serverUrl = normalizeServer(serverInput.value);
  } catch (e) {
    setStatus('آدرس سرور باید با http:// یا https:// شروع شود', '#b3261e');
    return;
  }
  serverInput.value = serverUrl;
  const token = tokenInput.value.trim();

  withPermission(serverUrl, () => {
    chrome.storage.local.set({ accountLabel: label, serverUrl, serverToken: token }, () => {
      setStatus('ذخیره شد: ' + label + ' → ' + serverUrl);
    });
  });
});

document.getElementById('test').addEventListener('click', () => {
  let serverUrl;
  try {
    serverUrl = normalizeServer(serverInput.value);
  } catch (e) {
    setStatus('آدرس سرور باید با http:// یا https:// شروع شود', '#b3261e');
    return;
  }
  serverInput.value = serverUrl;
  const token = tokenInput.value.trim();

  withPermission(serverUrl, async () => {
    setStatus('در حال تست ' + serverUrl + ' ...');
    try {
      const res = await fetch(serverUrl + '/health', {
        headers: token ? { 'X-Monitor-Token': token } : {}
      });
      if (res.ok) {
        setStatus('اتصال برقرار است (' + serverUrl + ')', '#2e7d32');
      } else if (res.status === 401) {
        setStatus('سرور جواب داد ولی توکن غلط است (401)', '#b3261e');
      } else if (res.status === 403) {
        setStatus('سرور این دامنه را قبول نکرد (403) — CM_ALLOWED_HOSTS را چک کن', '#b3261e');
      } else {
        setStatus('سرور با status ' + res.status + ' جواب داد', '#b3261e');
      }
    } catch (e) {
      setStatus('اتصال برقرار نشد: ' + e.message, '#b3261e');
    }
  });
});

(() => {
  const THROTTLE_MS = 5 * 60 * 1000; // 5 minutes between passive page syncs

  function findSesskey() {
    const input = document.querySelector('input[name="sesskey"]');
    if (input && input.value) return input.value;

    const logoutLink = document.querySelector('a[href*="sesskey="]');
    if (logoutLink) {
      const m = logoutLink.href.match(/sesskey=([A-Za-z0-9]+)/);
      if (m) return m[1];
    }

    for (const s of document.scripts) {
      const txt = s.textContent || "";
      const m = txt.match(/"sesskey"\s*:\s*"([A-Za-z0-9]+)"/);
      if (m) return m[1];
    }
    return null;
  }

  async function maybeSync() {
    if (/\/login\/index\.php/i.test(location.href)) return;
    const sesskey = findSesskey();
    if (!sesskey) return;

    const data = await chrome.storage.local.get("last_ebwise_sync_ms");
    const lastMs = Number(data.last_ebwise_sync_ms || 0);
    if (Date.now() - lastMs < THROTTLE_MS) return;

    chrome.runtime.sendMessage({ type: "EBWISE_PAGE_READY", sesskey }, () => {
      void chrome.runtime.lastError;
    });
  }

  setTimeout(() => {
    maybeSync().catch(() => {});
  }, 1500);
})();

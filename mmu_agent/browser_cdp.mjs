/**
 * Standard Playwright connectOverCDP adapter for Google Chrome / Microsoft Edge.
 * Enforces loopback-only CDP endpoints, single-origin tab uniqueness, and clean
 * client-only disconnect (never closes the user's browser window or tabs).
 */

export function validateLoopbackCdpUrl(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) {
    throw new Error("invalid_cdp_url");
  }
  let parsed;
  try {
    parsed = new URL(rawUrl.trim());
  } catch (_) {
    throw new Error("invalid_cdp_url");
  }
  const host = parsed.hostname.toLowerCase();
  const port = Number(parsed.port);
  if (
    parsed.protocol !== "http:" ||
    (host !== "127.0.0.1" && host !== "localhost") ||
    !Number.isInteger(port) ||
    port < 1024 ||
    port > 65535 ||
    parsed.username ||
    parsed.password ||
    (parsed.pathname && parsed.pathname !== "/") ||
    parsed.search ||
    parsed.hash
  ) {
    throw new Error("invalid_cdp_url");
  }
  return `http://${host}:${port}`;
}

export function isMatchingOrigin(rawUrl, expectedOrigin) {
  try {
    const url = new URL(rawUrl);
    const expected = new URL(expectedOrigin);
    return (
      url.origin === expected.origin &&
      url.protocol === expected.protocol &&
      !url.username &&
      !url.password
    );
  } catch (_) {
    return false;
  }
}

async function resolveConnector(injected) {
  if (typeof injected === "function") return injected;
  try {
    const mod = await import("playwright-core");
    if (typeof mod?.chromium?.connectOverCDP !== "function") {
      throw new Error("browser_dependency_missing");
    }
    return (endpoint, opts) => mod.chromium.connectOverCDP(endpoint, opts);
  } catch (_) {
    throw new Error("browser_dependency_missing");
  }
}

export async function acquireCdpPage({
  cdpUrl = "http://127.0.0.1:9224",
  origin,
  allowBlank = false,
  notFoundError = "login_required",
  connectOverCDP = null,
  timeoutMs = 10000,
}) {
  const normalizedUrl = validateLoopbackCdpUrl(cdpUrl);
  const connect = await resolveConnector(connectOverCDP);

  let browser;
  try {
    browser = await connect(normalizedUrl, { timeout: timeoutMs });
  } catch (_) {
    throw new Error("cdp_unavailable");
  }

  let closed = false;
  async function close() {
    if (closed) return;
    closed = true;
    try {
      await browser.close();
    } catch (_) {
      // Best-effort disconnect only.
    }
  }

  function listAllPages() {
    const contexts = typeof browser.contexts === "function" ? browser.contexts() : [];
    const pages = [];
    for (const ctx of contexts) {
      if (ctx && typeof ctx.pages === "function") {
        for (const p of ctx.pages()) pages.push(p);
      }
    }
    return pages;
  }

  async function findMatchingPages() {
    const matches = [];
    for (const candidate of listAllPages()) {
      try {
        const currentUrl = await candidate.url();
        if (isMatchingOrigin(currentUrl, origin)) matches.push(candidate);
      } catch (_) {
        // Ignore pages that cannot be inspected.
      }
    }
    return matches;
  }

  try {
    let matches = await findMatchingPages();
    if (!matches.length && allowBlank) {
      const all = listAllPages();
      if (all.length === 1) {
        const current = await all[0].url();
        if (
          current === "about:blank" ||
          current === "chrome://new-tab-page/" ||
          current === "edge://newtab/"
        ) {
          await all[0].goto(origin + "/", { timeout: timeoutMs });
          matches = await findMatchingPages();
        }
      }
    }

    if (matches.length !== 1) {
      throw new Error(matches.length ? "ambiguous_page" : notFoundError);
    }

    const selectedPage = matches[0];

    async function verifyControl() {
      if (typeof browser.isConnected === "function" && !browser.isConnected()) {
        throw new Error("cdp_unavailable");
      }
      if (typeof selectedPage.isClosed === "function" && selectedPage.isClosed()) {
        throw new Error("session_changed");
      }
      const currentMatches = await findMatchingPages();
      if (currentMatches.length !== 1) {
        throw new Error(currentMatches.length ? "ambiguous_page" : "session_changed");
      }
      if (currentMatches[0] !== selectedPage) {
        throw new Error("session_changed");
      }
    }

    return {
      backend: "cdp",
      cdpUrl: normalizedUrl,
      page: selectedPage,
      verifyControl,
      close,
    };
  } catch (err) {
    await close();
    throw err;
  }
}

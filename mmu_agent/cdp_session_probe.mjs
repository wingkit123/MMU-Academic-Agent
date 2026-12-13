import { isMatchingOrigin, validateLoopbackCdpUrl } from "./browser_cdp.mjs";

const cfg = globalThis.__MMU_SESSION_PROBE_CFG__;

function emit(obj) {
  console.log("MMU_SESSION_PROBE:" + JSON.stringify(obj));
}

if (!cfg) {
  emit({ status: "missing_config" });
} else {
  let browser = null;
  try {
    const normalizedUrl = validateLoopbackCdpUrl(cfg.cdpUrl || "http://127.0.0.1:9224");
    const mod = await import("playwright-core");
    if (typeof mod?.chromium?.connectOverCDP !== "function") {
      throw new Error("browser_dependency_missing");
    }
    browser = await mod.chromium.connectOverCDP(normalizedUrl, { timeout: 8000 });
    const contexts = typeof browser.contexts === "function" ? browser.contexts() : [];
    const ctx = contexts[0];
    if (!ctx) {
      throw new Error("cdp_unavailable");
    }

    const origin = String(cfg.origin || "").trim();
    const cookies = origin ? await ctx.cookies([origin]) : await ctx.cookies();

    let sesskey = null;
    let userid = null;
    if (cfg.extractSesskey && origin) {
      const pages = typeof ctx.pages === "function" ? ctx.pages() : [];
      for (const page of pages) {
        try {
          const url = await page.url();
          if (isMatchingOrigin(url, origin)) {
            const info = await page.evaluate(() => ({
              sesskey: typeof globalThis.M?.cfg?.sesskey === "string" ? globalThis.M.cfg.sesskey : null,
              userid: globalThis.M?.cfg?.userId ?? globalThis.M?.cfg?.userid ?? null,
            }));
            if (info?.sesskey) {
              sesskey = info.sesskey;
              userid = info.userid;
              break;
            }
          }
        } catch (_) {
          // Ignore non-inspectable page.
        }
      }
    }

    emit({
      status: "ok",
      cookies: cookies.map((c) => ({ name: c.name, value: c.value, domain: c.domain || "", path: c.path || "/" })),
      sesskey,
      userid,
    });
  } catch (err) {
    const known = new Set(["invalid_cdp_url", "browser_dependency_missing", "cdp_unavailable"]);
    emit({ status: known.has(err?.message) ? err.message : "cdp_unavailable" });
  } finally {
    if (browser) {
      try {
        await browser.close();
      } catch (_) {}
    }
  }
}

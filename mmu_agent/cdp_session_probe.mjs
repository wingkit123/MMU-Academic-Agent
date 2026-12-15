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
    let cookies = origin ? await ctx.cookies([origin]) : await ctx.cookies();
    let sesskey = null;
    let userid = null;
    if (cfg.extractSesskey) {
      if (origin !== "https://ebwise.mmu.edu.my") throw new Error("origin_mismatch");
      const matches = () => browser.contexts().flatMap(c => c.pages()).filter(p => isMatchingOrigin(p.url(), origin));
      const pages = matches();
      if (pages.length !== 1 || pages[0].context() !== ctx) throw new Error(pages.length ? "ambiguous_page" : "login_required");
      const { verifyMoodleProfile } = await import("./ego_bridge.mjs");
      const info = await pages[0].evaluate(verifyMoodleProfile, {origin, phase:"probe", expectedUserId:null});
      if (info.error) throw new Error(info.error);
      const after = await ctx.cookies([origin]);
      const signature = list => JSON.stringify(list.map(c => [c.name,c.domain,c.path,c.value]).sort());
      if (matches().length !== 1 || matches()[0] !== pages[0] || signature(cookies) !== signature(after))
        throw new Error("session_changed");
      cookies = after;
      sesskey = info.sesskey;
      userid = info.userid;
    }

    emit({
      status: "ok",
      cookies: cookies.map((c) => ({ name: c.name, value: c.value, domain: c.domain || "", path: c.path || "/" })),
      sesskey,
      userid,
    });
  } catch (err) {
    const known = new Set(["request_failed", "login_required", "session_changed", "origin_mismatch", "account_unverified", "ambiguous_page", "rate_limited", "invalid_cdp_url", "browser_dependency_missing", "cdp_unavailable"]);
    emit({ status: known.has(err?.message) ? err.message : "cdp_unavailable" });
  } finally {
    if (browser) {
      try {
        await browser.close();
      } catch (_) {}
    }
  }
}

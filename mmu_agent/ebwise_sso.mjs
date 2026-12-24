/**
 * One bounded eBwise Microsoft 365 sign-in attempt in the dedicated Chrome/Edge profile.
 *
 * Run only by mmu_agent.ebwise_sso after scheduled-sync.ps1 confirmed eBwise login_required and
 * verified that the 127.0.0.1 debugging listener belongs to the dedicated browser profile.
 *
 * It clicks the eBwise login page's own "Microsoft 365" link (or opens that exact same-origin
 * route) in the single eBwise tab and waits briefly. It never types into, clicks on, or reads
 * Microsoft pages, and it never reads or prints cookies, tokens, passwords, session keys or URLs.
 * If Microsoft asks for anything, the tab is left as it is for the user.
 *
 * Output: one line "MMU_EBWISE_SSO:{"state":...}" with one of STATES.
 */
import { isMatchingOrigin, validateLoopbackCdpUrl } from "./browser_cdp.mjs";

export const EBWISE_ORIGIN = "https://ebwise.mmu.edu.my";
export const LOGIN_URL = "https://ebwise.mmu.edu.my/login/index.php";
export const SSO_URL = "https://ebwise.mmu.edu.my/auth/oidc/?source=loginpage";
const SSO_REDIRECT_PREFIX = "https://ebwise.mmu.edu.my/auth/oidc/";
const MICROSOFT_HOSTS = new Set(["login.microsoftonline.com", "login.microsoft.com"]);
export const STATES = new Set([
  "signed_in", "user_action_required", "user_action_pending", "ambiguous_tabs",
  "account_mismatch", "verification_inconclusive", "sso_failed", "cdp_unavailable",
  "browser_dependency_missing", "account_not_pinned",
]);

function parse(raw) {
  try {
    const url = new URL(String(raw));
    return url.username || url.password ? null : url;
  } catch (_) {
    return null;
  }
}

export function isMicrosoftSignInUrl(raw) {
  const url = parse(raw);
  return !!url && url.protocol === "https:" && url.port === "" && MICROSOFT_HOSTS.has(url.hostname.toLowerCase());
}

/** A Microsoft sign-in page that will return to eBwise's OIDC callback. */
export function isEbwiseSsoPendingUrl(raw) {
  if (!isMicrosoftSignInUrl(raw)) return false;
  const redirects = parse(raw).searchParams.getAll("redirect_uri");
  return redirects.length === 1 && redirects[0].startsWith(SSO_REDIRECT_PREFIX);
}

export function isEbwisePage(raw) {
  return isMatchingOrigin(String(raw), EBWISE_ORIGIN);
}

/** eBwise pages that are part of signing in, not a signed-in page. */
export function isEbwiseSignInStep(raw) {
  const url = parse(raw);
  if (!url || !isEbwisePage(raw)) return false;
  return url.pathname.startsWith("/login/") || url.pathname.startsWith("/auth/oidc");
}

export function isEbwiseOidcStep(raw) {
  const url = parse(raw);
  return !!url && isEbwisePage(raw) && url.pathname.startsWith("/auth/oidc");
}

export function isSsoLinkHref(href) {
  const url = parse(href);
  return !!url && url.href === SSO_URL;
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function defaultVerify(page, expectedUserId) {
  // Same in-page Moodle profile check as cdp_session_probe.mjs. Only success/failure leaves this function.
  const { verifyMoodleProfile } = await import("./ego_bridge.mjs");
  const info = await page.evaluate(verifyMoodleProfile, { origin: EBWISE_ORIGIN, phase: "probe", expectedUserId });
  if (info && !info.error && Number(info.userid) === expectedUserId) return "signed_in";
  if (info?.error === "login_required") return "login_required";
  if (info?.error === "account_mismatch") return "account_mismatch";
  return "verification_inconclusive";
}

async function safeVerify(verify, page, expectedUserId) {
  try {
    const result = await verify(page, expectedUserId);
    if (result === true) return "signed_in";
    if (result === false) return "verification_inconclusive";
    return STATES.has(result) ? result : "verification_inconclusive";
  } catch (_) {
    return "verification_inconclusive";
  }
}

async function findSsoLinkIndex(page) {
  // Returns only an index; hrefs stay in the page.
  return page.evaluate(expected => {
    const anchors = [...document.querySelectorAll("a[href]")];
    return anchors.findIndex(a => a.href === expected && (!a.target || a.target === "_self"));
  }, SSO_URL);
}

async function resolveConnector(injected) {
  if (typeof injected === "function") return injected;
  const mod = await import("playwright-core");
  if (typeof mod?.chromium?.connectOverCDP !== "function") throw new Error("browser_dependency_missing");
  return (endpoint, opts) => mod.chromium.connectOverCDP(endpoint, opts);
}

export async function runSso({
  cdpUrl = "http://127.0.0.1:9224",
  expectedUserId = null,
  connectOverCDP = null,
  verify = defaultVerify,
  findLink = findSsoLinkIndex,
  waitMs = 20000,
  pollMs = 500,
  navTimeoutMs = 15000,
} = {}) {
  const endpoint = validateLoopbackCdpUrl(cdpUrl);
  if (!Number.isSafeInteger(expectedUserId) || expectedUserId <= 0) return { state: "account_not_pinned" };
  let webSocketEndpoint;
  try {
    const response = await fetch(`${endpoint}/json/version`, { redirect: "manual", signal: AbortSignal.timeout(5000) });
    if (!response.ok || response.type === "opaqueredirect") return { state: "cdp_unavailable" };
    const text = await response.text();
    if (text.length > 65536) return { state: "cdp_unavailable" };
    const version = JSON.parse(text);
    const ws = parse(version?.webSocketDebuggerUrl);
    const http = new URL(endpoint);
    if (!ws || ws.protocol !== "ws:" || ws.hostname !== "127.0.0.1" || ws.port !== http.port ||
        ws.username || ws.password || ws.search || ws.hash || !/^\/devtools\/browser\/[A-Za-z0-9_-]+$/.test(ws.pathname)) {
      return { state: "cdp_unavailable" };
    }
    webSocketEndpoint = ws.href;
  } catch (_) {
    return { state: "cdp_unavailable" };
  }
  let connect;
  try {
    connect = await resolveConnector(connectOverCDP);
  } catch (_) {
    return { state: "browser_dependency_missing" };
  }
  let browser;
  try {
    browser = await connect(webSocketEndpoint, { timeout: 8000, noDefaults: true });
  } catch (_) {
    return { state: "cdp_unavailable" };
  }
  try {
    const contexts = typeof browser.contexts === "function" ? browser.contexts() : [];
    const ctx = contexts[0];
    if (!ctx) return { state: "cdp_unavailable" };
    const pages = contexts.flatMap(c => c.pages());
    const microsoftPages = pages.filter(p => isMicrosoftSignInUrl(p.url()));
    if (microsoftPages.length) {
      // Only a uniquely identifiable eBwise OIDC handoff is called pending. Never inspect or activate
      // another Microsoft sign-in page, including Outlook or Teams.
      if (microsoftPages.length === 1 && isEbwiseSsoPendingUrl(microsoftPages[0].url())) {
        return { state: "user_action_pending" };
      }
      return { state: "ambiguous_tabs" };
    }
    const ebwise = pages.filter(p => isEbwisePage(p.url()));
    if (ebwise.length > 1) return { state: "ambiguous_tabs" };
    let page = ebwise[0];
    if (page && page.context() !== ctx) return { state: "ambiguous_tabs" };
    // An existing eBwise OIDC handoff may be navigating between eBwise and Microsoft. Leave it alone;
    // the next scheduled check will verify whether it completed.
    if (page && isEbwiseOidcStep(page.url())) return { state: "user_action_pending" };

    if (page && !isEbwiseSignInStep(page.url())) {
      const verified = await safeVerify(verify, page, expectedUserId);
      if (verified === "signed_in") return { state: "signed_in" };
      if (verified !== "login_required") return { state: verified };
    }
    // Reuse the single eBwise tab; open one only when there is none (fast-check needs exactly one).
    if (!page) page = await ctx.newPage();
    await page.goto(LOGIN_URL, { waitUntil: "domcontentloaded", timeout: navTimeoutMs });
    const current = page.url();
    if (isEbwisePage(current) && !isEbwiseSignInStep(current)) {
      // Moodle sent the login page straight back to a signed-in page.
      return { state: await safeVerify(verify, page, expectedUserId) };
    }
    if (isEbwisePage(current)) {
      const index = await findLink(page);
      if (Number.isInteger(index) && index >= 0) {
        const link = page.locator("a[href]").nth(index);
        const href = await link.getAttribute("href");
        const target = await link.getAttribute("target");
        let absolute;
        try { absolute = new URL(href, EBWISE_ORIGIN).href; } catch (_) { return { state: "sso_failed" }; }
        if (!isSsoLinkHref(absolute) || (target && target !== "_self")) return { state: "sso_failed" };
        // Do not fallback to a second navigation after a possibly dispatched click.
        await link.click({ timeout: 5000, noWaitAfter: true });
      } else {
        return { state: "sso_failed" };
      }
    } else if (!isMicrosoftSignInUrl(current)) {
      return { state: "sso_failed" };
    }

    const deadline = Date.now() + waitMs;
    while (Date.now() < deadline) {
      if (typeof page.isClosed === "function" && page.isClosed()) return { state: "sso_failed" };
      const url = page.url();
      if (isEbwisePage(url) && !isEbwiseSignInStep(url)) {
        try { await page.waitForLoadState("domcontentloaded", { timeout: 5000 }); } catch (_) {}
        const verified = await safeVerify(verify, page, expectedUserId);
        if (verified === "signed_in") return { state: "signed_in" };
        if (verified !== "login_required") return { state: verified };
      }
      await sleep(pollMs);
    }
    // Still on Microsoft (password, MFA, account picker, consent ...) or stuck: leave the tab for the user.
    if (typeof page.isClosed === "function" && page.isClosed()) return { state: "sso_failed" };
    if (isMicrosoftSignInUrl(page.url())) {
      try { await page.bringToFront(); } catch (_) {}
      return { state: "user_action_required" };
    }
    return { state: "sso_failed" };
  } catch (_) {
    return { state: "sso_failed" };
  } finally {
    // Disconnect the client only; the dedicated browser and its tabs stay open.
    try { await browser.close(); } catch (_) {}
  }
}

const cfg = globalThis.__MMU_EBWISE_SSO_CFG__;
if (cfg) {
  let result;
  try {
    result = await runSso({ cdpUrl: cfg.cdpUrl, expectedUserId: cfg.expectedUserId });
  } catch (_) {
    result = { state: "sso_failed" };
  }
  const state = STATES.has(result?.state) ? result.state : "sso_failed";
  console.log("MMU_EBWISE_SSO:" + JSON.stringify({ state }));
}

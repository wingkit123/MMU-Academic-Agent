// Synthetic-only experiment. Do not use with an authenticated site.
export async function interceptedNavigate(page, origin) {
  const parsed = new URL(origin);
  if (parsed.origin !== origin || parsed.protocol !== "http:" || parsed.hostname !== "127.0.0.1" || !parsed.port || parsed.username || parsed.password) throw Error("invalid_origin");
  await page.events();
  await page.cdp("Fetch.enable", {patterns:[{urlPattern:"*",resourceType:"Document",requestStage:"Request"}]});
  let settled = false, failure = null, rejected = false;
  const navigation = page.goto(origin + "/", {timeout:8000, waitUntil:"domcontentloaded"}).catch(e => { failure = e; }).finally(() => { settled = true; });
  try {
    const deadline = Date.now() + 9500;
    while (!settled && Date.now() < deadline) {
      const batch = await page.events();
      const events = Array.isArray(batch) ? batch : batch?.events;
      if (!Array.isArray(events)) throw Error("invalid_events");
      for (const event of events) {
        if (event?.method !== "Fetch.requestPaused") continue;
        const p = event.params;
        if (typeof p?.requestId !== "string" || typeof p?.request?.url !== "string") throw Error("invalid_event");
        let permitted = false;
        try { const u = new URL(p.request.url); permitted = u.origin === origin && u.protocol === parsed.protocol && !u.username && !u.password; } catch (_) {}
        if (permitted) await page.cdp("Fetch.continueRequest", {requestId:p.requestId});
        else { rejected = true; await page.cdp("Fetch.failRequest", {requestId:p.requestId,errorReason:"BlockedByClient"}); }
      }
      if (!settled) await new Promise(resolve => setTimeout(resolve, 20));
    }
    if (!settled) throw Error("navigation_timeout");
    await navigation;
    if (failure || rejected) throw Error("navigation_blocked");
    const final = new URL(await page.url());
    if (final.origin !== origin || final.protocol !== parsed.protocol || final.username || final.password) throw Error("origin_mismatch");
  } finally {
    if (settled) await page.cdp("Fetch.disable", {});
  }
}

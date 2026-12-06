// Fixed-origin navigation helper; the caller supplies only a prevalidated origin.
export async function guardedNavigate(page, origin) {
  const parsed = new URL(origin);
  if (parsed.origin !== origin || parsed.pathname !== "/" || parsed.search || parsed.hash || parsed.username || parsed.password) throw Error("invalid_origin");
  if (origin !== "https://ebwise.mmu.edu.my" && !(parsed.protocol === "http:" && parsed.hostname === "127.0.0.1" && parsed.port)) throw Error("invalid_origin");
  if (origin === "https://ebwise.mmu.edu.my") throw Error("guard_unverified");
  await page.cdp("Network.enable", {});
  await page.cdp("Network.setBlockedURLs", {urlPatterns:[{urlPattern:origin + "/*", block:false}], urls:["*"]});
  await page.goto(origin + "/", {timeout:10000, waitUntil:"domcontentloaded"});
  const final = new URL(await page.url());
  if (final.origin !== origin || final.protocol !== parsed.protocol || final.username || final.password) throw Error("origin_mismatch");
}

import { acquireCdpPage, isMatchingOrigin } from "./browser_cdp.mjs";

const origin = "https://clic.mmu.edu.my";
let session;
try {
  session = await acquireCdpPage({ cdpUrl: process.argv[2], origin, allowBlank: false, notFoundError: "clic_session_expired" });
  const { page, verifyControl } = session;
  const results = [];
  for (const frame of page.frames()) {
    if (!isMatchingOrigin(frame.url(), origin)) continue;
    if (frame !== page.mainFrame() && !(await (await frame.frameElement()).isVisible())) continue;
    const data = await frame.evaluate(() => {
      if (location.origin !== "https://clic.mmu.edu.my") return null;
      const body = document.body.innerText;
      if (/cmd=expire|cmd=login/i.test(location.href) || /session (has )?expired|sign in to peoplesoft/i.test(body)) {
        return { expired: true };
      }
      if (!/class search results|search results for classes/i.test(body) ||
          /shopping cart summary|confirm (your )?enrollment|drop classes confirmation/i.test(body)) return null;
      const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === "visible";
      const tables = [...document.querySelectorAll("table")].filter(visible).map(table =>
        [...table.rows].filter(visible).map(row => [...row.cells].filter(visible).map(cell =>
          (cell.innerText.trim() || cell.querySelector("img[alt]")?.alt || "").trim())));
      return { tables };
    });
    if (data?.expired) throw new Error("clic_session_expired");
    if (data?.tables.length) results.push(data.tables);
  }
  await verifyControl();
  if (results.length !== 1) throw new Error(results.length ? "ambiguous_page" : "class_search_required");
  console.log(JSON.stringify({ status: "ok", tables: results[0] }));
} catch (error) {
  const allowed = ["cdp_unavailable", "ambiguous_page", "class_search_required", "clic_session_expired",
                   "browser_dependency_missing", "session_changed", "invalid_cdp_url"];
  console.log(JSON.stringify({ status: allowed.includes(error.message) ? error.message : "class_search_required" }));
} finally {
  await session?.close();
}

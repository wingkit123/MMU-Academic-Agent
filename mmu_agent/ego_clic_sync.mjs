const cfg = globalThis.__MMU_CLIC_CFG__;
function emit(obj) {
  console.log("MMU_CLIC_RESULT:" + JSON.stringify(obj));
}

async function runClicSync(page, { isCdp, spaceId, finishPage }) {
  const startUrl = await page.url();

  // PeopleSoft keeps rendering after load; wait for network idle, capped at the old fixed delay.
  async function settle(maxMs) {
    if (typeof page.waitForLoadState !== "function") return page.waitForTimeout(maxMs);
    await page.waitForLoadState("networkidle", { timeout: maxMs }).catch(() => {});
  }

  async function extractPage() {
    return await page.evaluate(() => {
      const tables = [...document.querySelectorAll("table")].map((t) => {
        const headers = [...t.querySelectorAll("th")].map((th) => (th.textContent || "").trim()).filter(Boolean);
        const rows = [...t.querySelectorAll("tbody tr, tr")]
          .map((tr) => [...tr.querySelectorAll("td")].map((td) => (td.textContent || "").trim()))
          .filter((cells) => cells.some(Boolean));
        return { headers, rows };
      });
      const bestTable = tables.find((t) => t.headers.length > 0 && t.rows.length > 0) || { headers: [], rows: [] };
      return {
        url: location.href,
        title: document.title,
        headers: bestTable.headers,
        rows: bestTable.rows,
        body_text: (document.body?.innerText || "").slice(0, 40000),
      };
    });
  }

  function isExpired(snap) {
    return /cmd=expire|cmd=login/i.test(snap.url || "") || /session has expired/i.test((snap.body_text || "").slice(0, 1000));
  }

  const initial = await extractPage();
  if (isExpired(initial)) {
    await finishPage();
    emit({ status: "session_expired", url: initial.url, ...(spaceId != null ? { space_id: spaceId } : {}) });
    return;
  }

  const sections = cfg.sections || { attendance: true, class_schedule: true, examinations: true };
  let attendance = null;
  if (sections.attendance !== false) {
    await page.goto(cfg.urls.attendance);
    await settle(2500);
    attendance = await extractPage();
    if (isExpired(attendance)) {
      await finishPage();
      emit({ status: "session_expired", url: attendance.url, ...(spaceId != null ? { space_id: spaceId } : {}) });
      return;
    }
  }

  let class_schedule = null;
  if (sections.class_schedule !== false) {
    await page.goto(cfg.urls.class_schedule);
    await settle(2500);
    try {
      if (isCdp) {
        await page.click('text="View My Classes/Schedule"', { timeout: 5000 });
      } else {
        await page.click('text="View My Classes/Schedule"', { label: "Open View My Classes/Schedule" });
      }
      await settle(3000);
    } catch {
      // Keep current schedule view if already open
    }
    class_schedule = await extractPage();
  }

  let examinations = null;
  if (sections.examinations !== false) {
    await page.goto(cfg.urls.examinations);
    await settle(2500);
    examinations = await extractPage();
  }

  await page.goto(cfg.homeUrl || startUrl);
  await settle(1000);
  await finishPage();

  emit({
    status: "ok",
    browser_backend: isCdp ? "cdp" : "ego",
    ...(spaceId != null ? { space_id: spaceId } : {}),
    attendance,
    class_schedule,
    examinations,
  });
}

if (!cfg) {
  emit({ status: "missing_config" });
} else if (cfg.browserBackend === "cdp") {
  let cdpSession = null;
  try {
    const adapterUri = cfg.cdpAdapterUri || new URL("./browser_cdp.mjs", import.meta.url).href;
    const { acquireCdpPage } = await import(adapterUri);
    cdpSession = await acquireCdpPage({
      cdpUrl: cfg.cdpUrl,
      origin: "https://clic.mmu.edu.my",
      openUrl: cfg.homeUrl || "https://clic.mmu.edu.my/",
      notFoundError: "clic_tab_not_found",
    });
    await runClicSync(cdpSession.page, {
      isCdp: true,
      spaceId: null,
      finishPage: async () => {
        await cdpSession.verifyControl();
      },
    });
  } catch (err) {
    const known = new Set([
      "clic_tab_not_found",
      "ambiguous_page",
      "cdp_unavailable",
      "invalid_cdp_url",
      "browser_dependency_missing",
      "session_changed",
    ]);
    emit({ status: known.has(err?.message) ? err.message : "cdp_unavailable" });
  } finally {
    if (cdpSession) await cdpSession.close();
  }
} else {
  emit({ status: "cdp_only" });
}

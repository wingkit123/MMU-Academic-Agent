const cfg = globalThis.__MMU_CLIC_CFG__;
function emit(obj) {
  console.log("MMU_CLIC_RESULT:" + JSON.stringify(obj));
}

if (!cfg) {
  emit({ status: "missing_config" });
} else {
  const spaces = await listTaskSpaces();
  const entry = spaces.find(
    (s) =>
      (cfg.spaceId !== null && s.id === cfg.spaceId) ||
      (cfg.spaceName && String(s.name || "").includes(cfg.spaceName)),
  );
  if (!entry) {
    emit({ status: "space_not_found" });
  } else {
    const task =
      entry.ownership === "user"
        ? await claimTaskSpace(entry.id)
        : entry.ownership === "agentDelegatedToUser"
          ? await takeOverTaskSpace(entry.id)
          : await taskSpace(entry.id);

    const tabs = await task.tabs();
    const clicTab = tabs.find((t) => /clic\.mmu\.edu\.my/i.test(t.url || ""));
    if (!clicTab) {
      await task.finish({ keep: tabs.filter((t) => t.label).map((t) => t.label) });
      emit({ status: "clic_tab_not_found", space_id: task.spaceId });
    } else {
      const page = clicTab.label ? task.page(clicTab.label) : await task.adopt(clicTab.page);
      const startUrl = await page.url();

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
        await task.finish({ keep: [page.label] });
        emit({ status: "session_expired", url: initial.url, space_id: task.spaceId });
      } else {
        await page.goto(cfg.urls.attendance);
        await page.waitForTimeout(2500);
        const attendance = await extractPage();
        if (isExpired(attendance)) {
          await task.finish({ keep: [page.label] });
          emit({ status: "session_expired", url: attendance.url, space_id: task.spaceId });
        } else {
          await page.goto(cfg.urls.class_schedule);
          await page.waitForTimeout(2500);
          try {
            await page.click('text="View My Classes/Schedule"', { label: "Open View My Classes/Schedule" });
            await page.waitForTimeout(3000);
          } catch {
            // Keep current schedule view if already open
          }
          const class_schedule = await extractPage();

          await page.goto(cfg.urls.examinations);
          await page.waitForTimeout(2500);
          const examinations = await extractPage();

          await page.goto(cfg.homeUrl || startUrl);
          await page.waitForTimeout(1000);
          await task.finish({ keep: [page.label] });

          emit({
            status: "ok",
            space_id: task.spaceId,
            attendance,
            class_schedule,
            examinations,
          });
        }
      }
    }
  }
}

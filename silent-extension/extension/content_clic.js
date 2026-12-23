(() => {
  const EXPIRE_RE = /(cmd=expire|cmd=login|sign\s*in\s+to\s+peoplesoft|your\s+session\s+has\s+expired)/i;
  const TERM_RE = /(?:Term\s*(\d{4})\s*)?(Trimester\s+[A-Za-z/]+\s+\d{4})/i;
  const DAY_HEADER_RE = /\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?:,?\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}|\s+\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December))?\b/gi;
  const SLOT_RE = /(?:Time\s*)?(\d{1,2}:\d{2}\s*[AP]M)\s+([A-Z]{1,4}\s+[A-Z0-9]{3,8}|[A-Z]{2,5}\d{3,5}[A-Z0-9]?)\s+(Lecture|Tutorial|Lab|Laboratory|Practical|Seminar|Workshop|Studio)\s+Room:\s*(.*?)\s+Status:\s*(Enrolled|Waitlisted|Dropped)/gi;
  const PCT_RE = /(\d+(?:\.\d+)?)\s*%/;

  function normalizeCourseCode(code) {
    const c = clean(code);
    // PeopleSoft often splits "CDS6314" as "C DS6314" or "LMPU342K" as "LM PU342K"
    return c.replace(/^([A-Z]{1,2})\s+([A-Z]{2,4}\d{3,5}[A-Z0-9]?)$/, "$1$2");
  }

  let lastSentHash = { schedule: "", attendance: "" };
  let debounceTimer = null;

  function clean(v) {
    return String(v || "").replace(/\s+/g, " ").trim();
  }

  function extractTables() {
    const results = [];

    // 1. Standard HTML <table>
    for (const t of document.querySelectorAll("table")) {
      const headers = [...t.querySelectorAll("th")].map((th) => clean(th.textContent)).filter(Boolean);
      const rows = [...t.querySelectorAll("tbody tr, tr")]
        .map((tr) => [...tr.querySelectorAll("td")].map((td) => clean(td.textContent)))
        .filter((cells) => cells.some(Boolean));
      if (headers.length > 0 || rows.length > 0) {
        results.push({ headers, rows });
      }
    }

    // 2. PeopleSoft Fluid UI div/list grids (.ps_grid-div, .ps_grid-flex, .ps_grid-list)
    for (const grid of document.querySelectorAll(".ps_grid-div, .ps_grid-flex, .ps_grid-list")) {
      const headers = [...grid.querySelectorAll(".ps_grid-head .ps_grid-col, .ps_grid-head th")]
        .map((h) => clean(h.textContent))
        .filter(Boolean);
      const rows = [...grid.querySelectorAll(".ps_grid-row")]
        .map((row) => {
          const cells = [...row.querySelectorAll(".ps_grid-cell, td, .ps_box-value")]
            .map((c) => clean(c.textContent))
            .filter(Boolean);
          return cells;
        })
        .filter((cells) => cells.length > 0);
      if (rows.length > 0) {
        results.push({ headers, rows });
      }
    }

    return results;
  }

  function parseSchedule(bodyText, tables) {
    const termMatch = bodyText.match(TERM_RE);
    const term = termMatch ? clean(termMatch[0]) : "";
    const classes = [];

    // 1. Split full body text by weekday headers (handles multi-line PeopleSoft cells & "Time10:00AM")
    const dayMatches = [];
    DAY_HEADER_RE.lastIndex = 0;
    let dm;
    while ((dm = DAY_HEADER_RE.exec(bodyText)) !== null) {
      dayMatches.push({ label: clean(dm[0]), index: dm.index });
    }

    if (dayMatches.length > 0) {
      for (let i = 0; i < dayMatches.length; i++) {
        const start = dayMatches[i].index;
        const end = i + 1 < dayMatches.length ? dayMatches[i + 1].index : bodyText.length;
        const chunk = clean(bodyText.slice(start, end));
        SLOT_RE.lastIndex = 0;
        let sm;
        while ((sm = SLOT_RE.exec(chunk)) !== null) {
          classes.push({
            day: dayMatches[i].label,
            time: clean(sm[1]),
            course_code: normalizeCourseCode(sm[2]),
            component: clean(sm[3]),
            room: clean(sm[4]),
            status: clean(sm[5]),
          });
        }
      }
    }

    // 2. Fallback: scan entire flattened text if no weekday header matched
    if (classes.length === 0) {
      const flat = clean(bodyText);
      SLOT_RE.lastIndex = 0;
      let sm;
      while ((sm = SLOT_RE.exec(flat)) !== null) {
        classes.push({
          day: "",
          time: clean(sm[1]),
          course_code: normalizeCourseCode(sm[2]),
          component: clean(sm[3]),
          room: clean(sm[4]),
          status: clean(sm[5]),
        });
      }
    }

    // 3. Fallback: collect ALL matching schedule tables (never stop at first day table)
    const tableRows = [];
    if (classes.length === 0) {
      for (const t of tables) {
        const joined = t.headers.join(" ").toLowerCase();
        const looksLikeSchedule =
          /(class|course|schedule|time|room|day|days|instructor|meeting)/i.test(joined) ||
          t.rows.some((r) => /\d{1,2}:\d{2}\s*[AP]M/i.test(r.join(" ")));
        if (t.rows.length > 0 && looksLikeSchedule) {
          for (const r of t.rows.slice(0, 80)) {
            const obj = {};
            r.forEach((cell, i) => {
              obj[t.headers[i] || `col_${i}`] = cell;
            });
            tableRows.push(obj);
          }
        }
      }
    }

    if (classes.length === 0 && tableRows.length === 0) return null;
    return { term, classes, table_rows: tableRows };
  }

  function parseAttendance(bodyText, tables) {
    const termMatch = bodyText.match(TERM_RE);
    const term = termMatch ? clean(termMatch[0]) : "";
    if (/barred\s+by\s+finance\s+department/i.test(bodyText)) {
      return {
        term,
        records: [],
        notice: "Attendance is restricted by Finance Department due to outstanding fees.",
      };
    }
    const records = [];

    for (const t of tables) {
      const joined = t.headers.join(" ").toLowerCase();
      const hasPctRow = t.rows.some((r) => r.some((c) => PCT_RE.test(c)));
      if (t.rows.length > 0 && (/(attend|%|percent|present|absent)/i.test(joined) || hasPctRow)) {
        for (const r of t.rows) {
          if (!r.some(Boolean)) continue;
          const fields = {};
          r.forEach((cell, i) => {
            fields[t.headers[i] || `col_${i}`] = cell;
          });
          let percentage = null;
          for (const cell of r) {
            const pm = cell.match(PCT_RE);
            if (pm) {
              percentage = parseFloat(pm[1]);
              break;
            }
          }
          if (percentage !== null || Object.keys(fields).length >= 2) {
            records.push({ fields, percentage });
          }
        }
        if (records.length > 0) break;
      }
    }

    if (records.length === 0) return null;
    return { term, records };
  }

  function scanAndSend({ manual = false } = {}) {
    if (document.querySelector('input#userid, input#pwd, input[type="password"]')) {
      return { found: false, expired: true };
    }
    const bodyText = (document.body && document.body.innerText) || "";
    const url = location.href;

    if (EXPIRE_RE.test(url) || EXPIRE_RE.test(bodyText.slice(0, 1200))) {
      if (manual && window === window.top) {
        chrome.runtime.sendMessage(
          {
            type: "CLIC_EXTRACT_FAILED",
            section: "expired",
            reason: "CLiC 会话已过期，请重新登录后打开课表或出勤页。",
          },
          () => {
            void chrome.runtime.lastError;
          }
        );
      }
      return { found: false, expired: true };
    }

    if (!bodyText) return { found: false, expired: false };
    const tables = extractTables();
    let foundAny = false;

    const isAttendancePage =
      /ADMN_ATTENDANCE|ATTDNCE|attendance/i.test(url) ||
      /attendance\s*(percentage|summary|record|report)/i.test(bodyText.slice(0, 2000));
    const isSchedulePage =
      /ADMN_CLASS_SCHEDULE|CLS_SCHDLE|schedule|my\s+classes|weekly\s+schedule/i.test(url) ||
      /\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b/i.test(bodyText);

    if (isAttendancePage) {
      const attendance = parseAttendance(bodyText, tables);
      if (attendance) {
        foundAny = true;
        const hash = JSON.stringify(attendance);
        if (manual || hash !== lastSentHash.attendance) {
          lastSentHash.attendance = hash;
          chrome.runtime.sendMessage(
            {
              type: "CLIC_DATA",
              payload: { status: "ok", section: "attendance", attendance },
            },
            () => {
              void chrome.runtime.lastError;
            }
          );
        }
      }
    }

    if (isSchedulePage) {
      const schedule = parseSchedule(bodyText, tables);
      if (schedule) {
        foundAny = true;
        const hash = JSON.stringify(schedule);
        if (manual || hash !== lastSentHash.schedule) {
          lastSentHash.schedule = hash;
          chrome.runtime.sendMessage(
            {
              type: "CLIC_DATA",
              payload: { status: "ok", section: "schedule", schedule },
            },
            () => {
              void chrome.runtime.lastError;
            }
          );
        }
      }
    }

    return { found: foundAny, expired: false, isAttendancePage, isSchedulePage };
  }

  function scheduleScan() {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => {
      try {
        scanAndSend({ manual: false });
      } catch {
        // Ignore transient DOM mutation errors
      }
    }, 1500);
  }

  // Watch PeopleSoft SPA / AJAX DOM updates automatically
  if (document.body) {
    const observer = new MutationObserver(() => scheduleScan());
    observer.observe(document.body, { childList: true, subtree: true });
  }
  window.addEventListener("hashchange", scheduleScan);
  window.addEventListener("popstate", scheduleScan);

  // Allow popup/dashboard "Sync CLiC" button to trigger immediate scrape
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === "SCRAPE_CLIC_NOW") {
      const res = scanAndSend({ manual: true });
      if (res.found) {
        sendResponse(res);
      }
    }
  });

  // Initial scans after load
  setTimeout(() => scanAndSend({ manual: false }), 1800);
  setTimeout(() => scanAndSend({ manual: false }), 4500);
})();

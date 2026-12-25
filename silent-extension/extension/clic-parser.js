// Read-only parsers for MMU CLiC (PeopleSoft Fluid UI) pages.
// Mirrors mmu_agent/clic_parser.py so the extension reads the same fields as the desktop agent.
(function (root) {
  "use strict";

  const EXPIRE_RE = /(cmd=expire|cmd=login|sign\s*in\s+to\s+peoplesoft|your\s+session\s+has\s+expired)/i;
  // Split of EXPIRE_RE: the timeout page versus the plain sign-in page (signed out, not necessarily expired).
  const TIMEOUT_RE = /(cmd=expire|your\s+session\s+has\s+expired)/i;
  const SIGNIN_RE = /(cmd=login|sign\s*in\s+to\s+peoplesoft)/i;
  // The visible notice CLiC shows on "Attendance Percentage by Class" when Finance hides attendance.
  const ATTENDANCE_FINANCE_BLOCK_RE =
    /you\s+have\s+been\s+barred\s+by\s+(?:the\s+)?finance\s+department\s+from\s+seeing\s+your\s+attendance\s+due\s+to\s+outstanding\s+fees/i;
  const NOT_VIEWABLE_RE = /exam\s+timetable\s+is\s+not\s+viewable\s+at\s+this\s+time/i;
  const TERM_RE = /(?:Term\s*(\d{4})\s*)?(Trimester\s+[A-Za-z/]+\s+\d{4})/i;
  const DAY_HEADER_RE = new RegExp(
    "\\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\\s+" +
      "(January|February|March|April|May|June|July|August|September|October|November|December)\\s+" +
      "(\\d{1,2})\\b",
    "g"
  );
  const SLOT_RE = new RegExp(
    "(\\d{1,2}:\\d{2}\\s*[AP]M)\\s+" +
      "([A-Z]{1,4}\\s+[A-Z0-9]{4,8}|[A-Z]{2,5}\\d{3,5}[A-Z0-9]?)\\s+" +
      "(Lecture|Tutorial|Lab|Laboratory|Practical|Seminar|Workshop|Studio)\\s+" +
      "Room:\\s*(.*?)\\s+Status:\\s*(Enrolled|Waitlisted|Dropped)",
    "gi"
  );

  // Tolerant fallback for "View My Classes/Schedule" layouts that the strict SLOT_RE above does not match
  // (time ranges, abbreviated day or month names, a missing "Status:" label, LEC/TUT style components, or
  // the course code before the time). Used only when the strict parser finds no class at all.
  const WEEKDAY_BY_ABBR = {
    mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday",
  };
  const SHORT_DAY_BY_ABBR = { mo: "Monday", tu: "Tuesday", we: "Wednesday", th: "Thursday", fr: "Friday", sa: "Saturday", su: "Sunday" };
  const MONTH_BY_ABBR = {
    jan: "January", feb: "February", mar: "March", apr: "April", may: "May", jun: "June",
    jul: "July", aug: "August", sep: "September", oct: "October", nov: "November", dec: "December",
  };
  const MONTH_PART =
    "(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)";
  const LOOSE_DAY_HEADER_RE = new RegExp(
    "\\b(Mon(?:day)?|Tue(?:s(?:day)?)?|Wed(?:nesday)?|Thu(?:r(?:s(?:day)?)?)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)\\.?,?\\s+" +
      "(?:" + MONTH_PART + "\\.?\\s+(\\d{1,2})|(\\d{1,2})\\s+" + MONTH_PART + "\\.?)(?!\\d)(?:,?\\s+\\d{4}\\b)?",
    "gi"
  );
  const TIME_PART = "(?<![\\d:])(\\d{1,2}):(\\d{2})(?:\\s*([AP])\\.?\\s?M\\.?(?![A-Za-z]))?(?![\\d:])";
  const LOOSE_TIME_RE = new RegExp(
    TIME_PART + "(?:\\s*(?:-|\\u2013|\\u2014|to)\\s*\\d{1,2}:\\d{2}(?:\\s*[AP]\\.?\\s?M\\.?(?![A-Za-z]))?(?![\\d:]))?",
    "gi"
  );
  // Course codes; not a room ("Room: CQAR2006", "CQAR2006-FCI"), a month or a term number.
  const LOOSE_CODE_RE = /(?<![Rr][Oo][Oo][Mm]\s?:?\s?)\b([A-Z]{1,4} [A-Z]{0,3}\d{3,5}[A-Z]?|[A-Z]{2,5}\d{3,5}[A-Z]?)\b(?!-[A-Za-z])/g;
  const NOT_CODE_RE = /^(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC|TERM) \d+$/;
  const LOOSE_COMPONENT_RE = /\b(Lecture|Tutorial|Laboratory|Lab|Practical|Seminar|Workshop|Studio|LEC|TUT|PRA|SEM)\b/i;
  const COMPONENT_ABBR = { lec: "Lecture", tut: "Tutorial", pra: "Practical", sem: "Seminar" };
  const LOOSE_STATUS_RE = /\b(Enrolled|Wait\s?listed|Dropped)\b/i;
  const LOOSE_ROOM_RE =
    /\bRoom\s*:?\s*(.+?)(?=\s+(?:Status|Instructor|Enrolled|Waitlisted|Dropped|Lecture|Tutorial)\b|$)/i;
  const DAY_TOKEN_RE = /(?:^|\s)((?:Mo|Tu|We|Th|Fr|Sa|Su)+|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*$/;

  function clean(value) {
    return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
  }

  function capitalize(value) {
    const text = clean(value).toLowerCase();
    return text ? text[0].toUpperCase() + text.slice(1) : "";
  }

  function isExpired(url, bodyText) {
    return EXPIRE_RE.test(url || "") || EXPIRE_RE.test(String(bodyText || "").slice(0, 1200));
  }

  // "expired" for the PeopleSoft timeout page, "signed_out" for the sign-in page, otherwise null.
  function sessionPage(url, bodyText) {
    const head = String(bodyText || "").slice(0, 1200);
    if (TIMEOUT_RE.test(url || "") || TIMEOUT_RE.test(head)) return "expired";
    if (SIGNIN_RE.test(url || "") || SIGNIN_RE.test(head)) return "signed_out";
    return null;
  }

  // True when the visible page text carries the Finance Department attendance block notice.
  // Read-only text match; it does not look for any other way to reach the attendance data.
  function isAttendanceFinanceBlocked(bodyText) {
    return ATTENDANCE_FINANCE_BLOCK_RE.test(clean(bodyText));
  }

  function extractTerm(bodyText) {
    const m = TERM_RE.exec(bodyText || "");
    if (!m) return null;
    const label = clean(m[2]);
    return m[1] ? `${m[1]} - ${label}` : label;
  }

  const FLOAT_RE = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i;

  function normalizeCourseCode(subjectArea, catalogueNumber) {
    return `${clean(subjectArea)}${clean(catalogueNumber)}`.replace(/\s+/g, "").toUpperCase();
  }

  function parseFloatPct(value) {
    const text = clean(value).replace(/%+$/, "").trim();
    if (!text || !FLOAT_RE.test(text)) return null;
    const n = Number(text);
    return Number.isFinite(n) ? Math.round(n * 1000) / 1000 : null;
  }

  function stripHeaderPrefix(cell, rawHeader) {
    const text = clean(cell);
    const hdr = clean(rawHeader);
    if (hdr && text.toLowerCase().startsWith(hdr.toLowerCase())) return text.slice(hdr.length).trim();
    return text;
  }

  function slotRecord(slot, day, dateLabel) {
    return {
      day: day,
      date_label: dateLabel,
      start_time: clean(slot[1]).toUpperCase(),
      course_code: slot[2].replace(/\s+/g, "").toUpperCase(),
      course_component: capitalize(slot[3]),
      room: clean(slot[4]),
      status: capitalize(slot[5]),
    };
  }

  function parseClassSchedule(bodyText) {
    const text = clean(bodyText);
    const days = [...text.matchAll(DAY_HEADER_RE)];
    const records = [];
    if (days.length) {
      days.forEach((m, i) => {
        const start = m.index + m[0].length;
        const end = i + 1 < days.length ? days[i + 1].index : text.length;
        for (const slot of text.slice(start, end).matchAll(SLOT_RE)) {
          records.push(slotRecord(slot, m[1], `${m[1]}, ${m[2]} ${m[3]}`));
        }
      });
    } else {
      for (const slot of text.matchAll(SLOT_RE)) records.push(slotRecord(slot, null, null));
    }
    if (!records.length) looseSchedule(text, records);
    return { status: records.length ? "available" : "empty", term: extractTerm(text), records: records };
  }

  // "10", "30", "pm" -> "10:30PM"; a 24-hour "14:00" -> "2:00PM". Null when out of range.
  function normTime(h, m, ap) {
    const hour = Number(h);
    if (Number(m) > 59) return null;
    if (ap) return hour >= 1 && hour <= 12 ? `${hour}:${m}${ap.toUpperCase()}M` : null;
    if (hour > 23) return null;
    return `${hour % 12 || 12}:${m}${hour < 12 ? "AM" : "PM"}`;
  }

  function looseComponent(region) {
    const m = LOOSE_COMPONENT_RE.exec(region || "");
    if (!m) return "";
    return COMPONENT_ABBR[m[1].toLowerCase()] || capitalize(m[1]);
  }

  function looseStatus(region) {
    const m = LOOSE_STATUS_RE.exec(region || "");
    return m ? capitalize(m[1].replace(/\s+/g, "")) : "";
  }

  function looseRoom(region) {
    const m = LOOSE_ROOM_RE.exec(region || "");
    return m ? clean(m[1]).slice(0, 80) : "";
  }

  // Weekday tokens just before a time in an undated list ("MoWe 10:00AM", "Monday 10:00AM").
  function looseDays(before) {
    const m = DAY_TOKEN_RE.exec(String(before || "").slice(-40));
    if (!m) return [null];
    if (WEEKDAY_BY_ABBR[m[1].slice(0, 3).toLowerCase()] === m[1]) return [m[1]];
    return m[1].match(/../g).map((d) => SHORT_DAY_BY_ABBR[d.toLowerCase()]);
  }

  function looseSlots(segment, header, push) {
    const times = [...segment.matchAll(LOOSE_TIME_RE)];
    const codes = [...segment.matchAll(LOOSE_CODE_RE)].filter((c) => !NOT_CODE_RE.test(c[1]));
    if (!times.length || !codes.length) return;
    // Calendar style puts the time first ("10:00AM CDS6214 Tutorial"); list style puts the course first.
    const timeFirst = times[0].index < codes[0].index;
    let carried = null;
    times.forEach((tm, k) => {
      const start = tm.index;
      const end = start + tm[0].length;
      const prevEnd = k ? times[k - 1].index + times[k - 1][0].length : 0;
      const nextStart = k + 1 < times.length ? times[k + 1].index : segment.length;
      const before = segment.slice(prevEnd, start);
      const after = segment.slice(end, nextStart);
      const time = normTime(tm[1], tm[2], tm[3]);
      if (!time) return;
      let code = null;
      let component = "";
      let status = "";
      if (timeFirst) {
        code = codes.find((c) => c.index >= end && c.index < nextStart) || null;
        component = looseComponent(after);
        status = looseStatus(after);
      } else {
        const inBefore = codes.filter((c) => c.index >= prevEnd && c.index < start);
        if (inBefore.length) carried = inBefore[inBefore.length - 1];
        code = carried;
        component = looseComponent(before);
        status = code ? looseStatus(segment.slice(code.index, nextStart)) : "";
      }
      if (!code || !(component || status)) return;
      const days = header ? [header.day] : looseDays(before);
      for (const day of days) {
        push({
          day: day,
          date_label: header ? header.label : null,
          start_time: time,
          course_code: code[1].replace(/\s+/g, "").toUpperCase(),
          course_component: component,
          room: looseRoom(after),
          status: status,
        });
      }
    });
  }

  function looseSchedule(text, out) {
    const seen = new Set();
    const push = (r) => {
      const key = [r.date_label, r.day, r.start_time, r.course_code, r.course_component].join("|");
      if (seen.has(key)) return;
      seen.add(key);
      out.push(r);
    };
    const heads = [...text.matchAll(LOOSE_DAY_HEADER_RE)];
    if (!heads.length) {
      looseSlots(text, null, push);
      return;
    }
    heads.forEach((m, i) => {
      const day = WEEKDAY_BY_ABBR[m[1].slice(0, 3).toLowerCase()];
      const month = MONTH_BY_ABBR[(m[2] || m[5]).slice(0, 3).toLowerCase()];
      const num = Number(m[3] || m[4]);
      const start = m.index + m[0].length;
      const end = i + 1 < heads.length ? heads[i + 1].index : text.length;
      looseSlots(text.slice(start, end), { day: day, label: `${day}, ${month} ${num}` }, push);
    });
  }

  function parseAttendance(headers, rows, bodyText, threshold) {
    const barring = typeof threshold === "number" ? threshold : 80;
    const rawHeaders = (headers || []).map(clean);
    const norm = rawHeaders.map((h) => h.toLowerCase());
    const records = [];
    for (const rawRow of rows || []) {
      const cells = (Array.isArray(rawRow) ? rawRow : []).map(clean);
      if (!cells.some(Boolean)) continue;
      const mapped = {};
      for (let i = 0; i < Math.min(norm.length, cells.length); i++) {
        mapped[norm[i]] = stripHeaderPrefix(cells[i], rawHeaders[i]);
      }
      const subject = mapped["subject area"] || "";
      const catalogue = mapped["subject/catalogue#"] || "";
      const classNumber = mapped["class number"] || "";
      if (!(classNumber || subject || catalogue)) continue;
      const current = parseFloatPct(mapped["current attendance %"]);
      const flag = mapped["lecturer's barring list"] || "";
      records.push({
        class_number: classNumber,
        subject_area: subject,
        catalogue_number: catalogue,
        course_code: normalizeCourseCode(subject, catalogue),
        course_component: mapped["course component"] || "",
        course_description: mapped["course description"] || "",
        lecturers_barring_list: flag || null,
        current_attendance_pct: current,
        barring_process_attendance_pct: parseFloatPct(mapped["barring process attendance %"]),
        last_updated_by: mapped["last updated by"] || null,
        last_updated_date: mapped["last updated date"] || null,
        at_risk: (current !== null && current < barring) || ["y", "yes", "barred"].includes(flag.toLowerCase()),
      });
    }
    return {
      status: records.length ? "available" : "empty",
      term: extractTerm(clean(bodyText)),
      barring_threshold_pct: barring,
      at_risk_count: records.filter((r) => r.at_risk).length,
      records: records,
    };
  }

  function parseAttendanceFromTables(tables, bodyText) {
    const table = (tables || []).find((tb) => {
      const h = (tb.headers || []).map((x) => clean(x).toLowerCase());
      return h.includes("current attendance %") || (h.includes("class number") && h.includes("subject area"));
    });
    if (!table) return { status: "empty", term: null, barring_threshold_pct: 80, at_risk_count: 0, records: [] };
    return parseAttendance(table.headers, table.rows, bodyText);
  }

  function parseExamTimetable(headers, rows, bodyText) {
    const text = clean(bodyText);
    if (NOT_VIEWABLE_RE.test(text)) {
      return {
        status: "not_viewable",
        term: extractTerm(text),
        message: "Exam timetable is not viewable on CLIC at this time.",
        records: [],
      };
    }
    const rawHeaders = (headers || []).map(clean);
    const norm = rawHeaders.map((h) => h.toLowerCase());
    const records = [];
    for (const rawRow of rows || []) {
      const cells = (Array.isArray(rawRow) ? rawRow : []).map(clean);
      if (!cells.some(Boolean)) continue;
      if (norm.length) {
        const record = {};
        for (let i = 0; i < Math.min(norm.length, cells.length); i++) {
          record[norm[i]] = stripHeaderPrefix(cells[i], rawHeaders[i]);
        }
        records.push(record);
      } else {
        records.push({ cells: cells });
      }
    }
    return {
      status: records.length ? "available" : "empty",
      term: extractTerm(text),
      records: records,
    };
  }

  root.MMUClicParser = Object.freeze({
    isExpired,
    sessionPage,
    isAttendanceFinanceBlocked,
    extractTerm,
    normalizeCourseCode,
    parseClassSchedule,
    parseAttendance,
    parseAttendanceFromTables,
    parseExamTimetable,
  });
})(globalThis);

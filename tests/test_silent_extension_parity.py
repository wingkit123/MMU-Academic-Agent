"""Parity tests comparing silent-extension/extension/clic-parser.js against mmu_agent/clic_parser.py."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from mmu_agent import clic_parser

REPO_ROOT = Path(__file__).resolve().parents[1]
JS_PARSER_PATH = REPO_ROOT / "silent-extension" / "extension" / "clic-parser.js"

_NODE_RUNNER = r"""
const fs = require("fs");
const vm = require("vm");

const parserPath = process.argv[1];
const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const sandbox = { globalThis: {} };
sandbox.globalThis = sandbox;
vm.runInNewContext(fs.readFileSync(parserPath, "utf8"), sandbox, { filename: parserPath });

const parser = sandbox.MMUClicParser;
const results = payload.map(({ fn, args }) => {
  if (typeof parser[fn] !== "function") {
    throw new Error(`Missing MMUClicParser.${fn}`);
  }
  return parser[fn](...args);
});
process.stdout.write(JSON.stringify(results));
"""


def _run_js_batch(calls: list[tuple[str, list[object]]]) -> list[object]:
    request = [{"fn": fn, "args": args} for fn, args in calls]
    proc = subprocess.run(
        ["node", "-e", _NODE_RUNNER, str(JS_PARSER_PATH)],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _without_source_url(payload: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in payload.items() if k != "source_url"}


def test_is_clic_session_expired_parity():
    cases = [
        ("https://clic.mmu.edu.my/psp/csprd/EMPLOYEE/SA/?cmd=expire", ""),
        ("https://clic.mmu.edu.my/psp/csprd/?CMD=LOGIN", ""),
        ("https://clic.mmu.edu.my/psc/csprd/", "Please Sign In to PeopleSoft to continue."),
        ("https://clic.mmu.edu.my/psc/csprd/", "Notice: Your session has expired."),
        ("https://clic.mmu.edu.my/psc/csprd/", ("x" * 1205) + "Your session has expired."),
        (clic_parser.CLIC_URLS["attendance"], "My Class Attendance Trimester Oct/Nov 2026"),
        ("", ""),
        (None, None),
    ]
    js_results = _run_js_batch([("isExpired", [url, body]) for url, body in cases])
    for (url, body), js_val in zip(cases, js_results, strict=True):
        py_val = clic_parser.is_clic_session_expired(url, body)
        assert js_val is py_val, f"Mismatch for ({url!r}, {str(body)[:40]!r}): js={js_val!r} py={py_val!r}"


def test_extract_term_parity():
    cases = [
        "Term2630 Trimester Oct/Nov 2026 Enrolled Classes",
        "Term 2610   Trimester   March/April  2026",
        "Class Schedule Trimester Oct/Nov 2026 Undergraduate",
        "term2530 trimester jul/aug 2025",
        "No term mentioned on this page",
        "",
        None,
    ]
    js_results = _run_js_batch([("extractTerm", [text]) for text in cases])
    for text, js_val in zip(cases, js_results, strict=True):
        py_val = clic_parser.extract_term(text)
        assert js_val == py_val, f"Mismatch for {text!r}: js={js_val!r} py={py_val!r}"


def test_normalize_course_code_parity():
    cases = [
        ("C", "DS6214"),
        ("  c  ", "  ds 6214 "),
        ("TCP", "1101"),
        ("tds 2111", ""),
        ("", ""),
        (None, "ds6224"),
    ]
    js_results = _run_js_batch([("normalizeCourseCode", [subj, cat]) for subj, cat in cases])
    for (subj, cat), js_val in zip(cases, js_results, strict=True):
        py_val = clic_parser.normalize_course_code(subj, cat)
        assert js_val == py_val, f"Mismatch for ({subj!r}, {cat!r}): js={js_val!r} py={py_val!r}"


def test_parse_attendance_parity():
    headers = [
        "Class Number",
        "Subject Area",
        "Subject/Catalogue#",
        "Course Component",
        "Course Description",
        "Lecturer's Barring List",
        "Current Attendance %",
        "Barring Process Attendance %",
        "Last Updated By",
        "Last Updated Date",
    ]
    normal_and_fluid_rows = [
        [
            "Class Number3725",
            "Subject AreaC",
            "Subject/Catalogue#DS6214",
            "Course ComponentLecture",
            "Course DescriptionDATA SCIENCE FUNDAMENTALS",
            "Lecturer's Barring List",
            "Current Attendance %100.000",
            "Barring Process Attendance %0.000",
            "Last Updated ByDR ALI",
            "Last Updated Date2026-12-01",
        ],
        [
            "3728",
            "C",
            "DS6224",
            "Tutorial",
            "STATISTICAL DATA ANALYSIS",
            "",
            "79.999%",
            "0.000%",
            "",
            "",
        ],
        [
            "3730",
            "C",
            "OB6223",
            "Lecture",
            "OBJECT ORIENTED ANALYSIS",
            "",
            "80.000",
            "80.000",
            "ADMIN",
            "2026-12-02",
        ],
        [
            "3731",
            "C",
            "DS6314",
            "Lab",
            "MACHINE LEARNING",
            "Yes",
            "92.5%",
            "90.0%",
            "",
            "",
        ],
        [
            "3732",
            "C",
            "DS6399",
            "Seminar",
            "CAPSTONE",
            "Barred",
            "N/A",
            "0x10",
            "",
            "",
        ],
        ["", "", "", "", "", "", "", "", "", ""],
        ["", "", "", "Lecture", "IGNORED ROW WITHOUT IDENTIFIERS", "", "50.0", "", "", ""],
    ]

    cases = [
        (headers, normal_and_fluid_rows, "Term2630 Trimester Oct/Nov 2026 Enrolled Classes", 80.0),
        (headers, normal_and_fluid_rows, "Trimester Oct/Nov 2026", 85.0),
        (headers, [], "Term2630 Trimester Oct/Nov 2026", 80.0),
        ([], [["3725", "C", "DS6214"]], "", 80.0),
        (None, None, "", 80.0),
        (["Class Number", "Current Attendance %"], [["1001", "75.125%"], ["1002"]], "No term", 80.0),
    ]

    js_results = _run_js_batch(
        [("parseAttendance", [h, r, body, threshold]) for h, r, body, threshold in cases]
    )
    for (h, r, body, threshold), js_val in zip(cases, js_results, strict=True):
        py_val = _without_source_url(
            clic_parser.parse_attendance(h, r, body_text=body, barring_threshold=threshold)
        )
        assert js_val == py_val


def test_parse_class_schedule_parity():
    dated_week = (
        "Class Schedule Term2630 Trimester Oct/Nov 2026 Undergraduate "
        "Monday December 7 "
        "8:00AM C DS6214 Lecture Room: CQCR1001-FCI Hall Status: Enrolled "
        "10:00 AM TCP1101 Laboratory Room: CQAR2006-FCI Lab Status: Waitlisted "
        "Tuesday December 8 "
        "12:00PM C OB6223 Tutorial Room: CQCR2001-FCI Classroom Status: Enrolled "
        "2:30PM C DS6314 Practical Room: CQAR3002-FCI Computing Lab Status: Dropped "
        "Wednesday December 9 "
        "4:00PM C DS6400 Workshop Room: Studio 3 Status: Enrolled"
    )
    undated_strict = (
        "Trimester Oct/Nov 2026 "
        "9:00AM CDS6214 Seminar Room: FCI-101 Status: Enrolled "
        "11:30AM C DS6224 Studio Room: FCI-102 Status: Enrolled"
    )
    cases = [
        dated_week,
        undated_strict,
        "Term2630 Trimester Oct/Nov 2026 Monday December 7 No classes scheduled",
        "Random malformed page content without schedule entries",
        "",
        None,
    ]
    js_results = _run_js_batch([("parseClassSchedule", [body]) for body in cases])
    for body, js_val in zip(cases, js_results, strict=True):
        py_val = _without_source_url(clic_parser.parse_class_schedule(body or ""))
        assert js_val == py_val


def test_parse_exam_timetable_parity():
    cases = [
        (
            [],
            [],
            "Term2630 Trimester Oct/Nov 2026 Your Exam Timetable is not viewable at this time.",
        ),
        (
            ["Course", "Date", "Time", "Venue"],
            [
                ["CourseCDS6214", "Date2027-02-20", "Time09:00 AM", "VenueExam Hall A"],
                ["CDS6224", "2027-02-22", "02:30 PM", "Exam Hall B"],
                ["", "", "", ""],
            ],
            "Term2630 Trimester Oct/Nov 2026 My Exam Timetable",
        ),
        (
            [],
            [["CDS6214", "2027-02-20", "09:00 AM"]],
            "Trimester Oct/Nov 2026",
        ),
        (
            ["Course", "Venue"],
            [["CDS6214"]],
            "",
        ),
        (None, None, ""),
    ]
    js_results = _run_js_batch(
        [("parseExamTimetable", [h, r, body]) for h, r, body in cases]
    )
    for (h, r, body), js_val in zip(cases, js_results, strict=True):
        py_val = _without_source_url(clic_parser.parse_exam_timetable(h, r, body_text=body))
        assert js_val == py_val


@pytest.mark.parametrize(
    "body_text,expected_status",
    [
        ("EXAM TIMETABLE IS NOT VIEWABLE AT THIS TIME", "not_viewable"),
        ("My Exam Timetable", "empty"),
    ],
)
def test_parse_exam_timetable_status_edge_cases(body_text: str, expected_status: str):
    py_val = _without_source_url(clic_parser.parse_exam_timetable([], [], body_text=body_text))
    (js_val,) = _run_js_batch([("parseExamTimetable", [[], [], body_text])])
    assert py_val["status"] == expected_status
    assert js_val == py_val

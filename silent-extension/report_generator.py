"""Generate a clean human-readable local Markdown summary (data/report.md)
from data/snapshot.json. 100% local, zero Google Calendar sync.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any


def _fmt_iso(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone()
        return parsed.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso_str)


def _days_left_badge(due_ts: int | float | None, status: str) -> str:
    if status == "submitted_or_closed":
        return "已提交/已关闭"
    if not due_ts:
        return status or "待定"
    now_ts = dt.datetime.now(dt.timezone.utc).timestamp()
    diff_hours = (float(due_ts) - now_ts) / 3600.0
    if diff_hours < 0:
        return f"🔴 已逾期 ({abs(int(diff_hours // 24))}天前)"
    if diff_hours <= 48:
        return f"🟠 紧急 ({int(diff_hours)}小时内)"
    days = int(diff_hours // 24)
    if days <= 7:
        return f"🟡 剩余 {days} 天"
    return f"🟢 剩余 {days} 天"


def build_markdown_report(snapshot: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# MMU 学业数据本地汇总报告")
    lines.append("")
    lines.append(f"- **最后更新时间**：{_fmt_iso(snapshot.get('last_updated'))}")
    lines.append(f"- **同步状态**：`{snapshot.get('overall_status', 'pending')}`（纯本地只读，不同步 Google Calendar）")
    lines.append("")

    eb = snapshot.get("ebwise") or {}
    assignments = sorted(
        eb.get("assignments") or [],
        key=lambda x: x.get("due_timestamp") or 9_999_999_999,
    )
    announcements = eb.get("announcements") or []

    # 1. Assignments
    lines.append("## 1. 近期作业与截止日期（eBwise）")
    lines.append("")
    if not assignments:
        lines.append("_暂无即将到期的作业，或尚未从 eBwise 同步。_")
    else:
        lines.append("| 紧急程度 | 截止时间 | 课程 | 任务名称 |")
        lines.append("| --- | --- | --- | --- |")
        for a in assignments:
            badge = _days_left_badge(a.get("due_timestamp"), a.get("status", ""))
            due_str = _fmt_iso(a.get("due_at"))
            course = (a.get("course") or "—").replace("|", "/")
            title = (a.get("title") or "—").replace("|", "/")
            url = a.get("url") or ""
            title_cell = f"[{title}]({url})" if url else title
            lines.append(f"| {badge} | {due_str} | {course} | {title_cell} |")
    lines.append("")

    # 2. Announcements
    lines.append("## 2. 最新课程公告（eBwise）")
    lines.append("")
    if not announcements:
        lines.append("_暂无公告记录，或尚未从 eBwise 同步。_")
    else:
        for ann in announcements[:15]:
            posted = _fmt_iso(ann.get("posted_at"))
            course = ann.get("course") or "未知课程"
            title = ann.get("title") or "无标题"
            author = ann.get("author") or ""
            snippet = ann.get("snippet") or ""
            url = ann.get("url") or ""
            title_md = f"[{title}]({url})" if url else title
            meta = f"{posted} · {course}" + (f" · {author}" if author else "")
            lines.append(f"- **{title_md}**（{meta}）")
            if snippet:
                lines.append(f"  > {snippet}")
    lines.append("")

    # 3. CLiC Attendance
    clic = snapshot.get("clic") or {}
    att = clic.get("attendance") or {}
    att_records = att.get("records") or []
    lines.append("## 3. 各科出勤率（CLiC）")
    lines.append("")
    if not att_records:
        lines.append("_尚未同步出勤数据（在浏览器中打开一次 CLiC 出勤页即可自动更新）。_")
    else:
        if att.get("term"):
            lines.append(f"**学期**：{att['term']}")
            lines.append("")
        for rec in att_records:
            pct = rec.get("percentage")
            warn = " ⚠️ 低于 80%" if (pct is not None and pct < 80.0) else ""
            fields = rec.get("fields") or {}
            summary = " | ".join(f"{k}: {v}" for k, v in fields.items() if v)
            lines.append(f"- {summary}{warn}")
    lines.append("")

    # 4. CLiC Schedule
    sched = clic.get("schedule") or {}
    classes = sched.get("classes") or []
    table_rows = sched.get("table_rows") or []
    lines.append("## 4. 当前课表（CLiC）")
    lines.append("")
    if not classes and not table_rows:
        lines.append("_尚未同步课表数据（在浏览器中打开一次 CLiC 课表页即可自动更新）。_")
    else:
        if sched.get("term"):
            lines.append(f"**学期**：{sched['term']}")
            lines.append("")
        if classes:
            lines.append("| 日期/星期 | 时间 | 课程代码 | 类型 | 教室 | 状态 |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for c in classes:
                lines.append(
                    f"| {c.get('day', '—')} | {c.get('time', '—')} | {c.get('course_code', '—')} "
                    f"| {c.get('component', '—')} | {c.get('room', '—')} | {c.get('status', '—')} |"
                )
        elif table_rows:
            headers = list(table_rows[0].keys())
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for row in table_rows:
                lines.append("| " + " | ".join(str(row.get(h, "")).replace("|", "/") for h in headers) + " |")
    lines.append("")

    return "\n".join(lines)


def write_markdown_report(snapshot: dict[str, Any], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".md.tmp")
    tmp.write_text(build_markdown_report(snapshot), encoding="utf-8")
    os.replace(tmp, target)

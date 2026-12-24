"""Google Calendar adapters. A sync keeps the same provider from search through write."""
import json
import os
from typing import Protocol
from urllib.parse import quote

import httpx

from . import gcal_auth as auth
from .client import MoodleError
from .gcal_oauth_config import credentials


class Provider(Protocol):
    def search_events(self, calendar_id, query="MMU-SYNC-KEY", max_results=250): ...
    def create_event(self, calendar_id, event_payload): ...
    def update_event(self, calendar_id, event_id, event_payload): ...
    def create_recurring_event(self, calendar_id, event_payload): ...


def mode():
    value = os.getenv("MMU_CALENDAR_PROVIDER", "auto").lower()
    if value not in ("auto", "native", "gcalendar_cli"):
        raise MoodleError("gcalendar_provider_invalid", "Choose auto, native or gcalendar_cli.")
    return value


def select(run, find) -> Provider:
    choice = mode()
    if choice == "native" or (choice == "auto" and auth.private_path(auth.TOKEN).exists()):
        auth.load_token()
        return Native()
    if choice == "auto" and credentials()[1]:
        try:
            find()
        except MoodleError:
            raise auth.auth_error() from None
    return CLI(run)


def invalid():
    return MoodleError("gcalendar_invalid_response", "Invalid Calendar response. Check Calendar before retrying.")


def created(row):
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"].strip():
        raise invalid()
    return row


class CLI:
    # The gcalendar CLI arguments used here have no per-event notification option, so a sync that
    # asks for custom notifications is stopped before writing rather than writing events without them.
    supports_reminders = False

    def __init__(self, run):
        self.run = run

    def search_events(self, calendar_id, query="MMU-SYNC-KEY", max_results=250):
        raw = self.run(["readonly", "search", query, "--cal", calendar_id, "--max", str(max_results), "--json"])
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            raise MoodleError("gcalendar_invalid_response", "gcalendar search did not return JSON.") from None

    def _write(self, command, calendar_id, ev, event_id=None):
        args = ["mutate", command]
        if event_id:
            args.append(event_id)
        recurring = command == "recurring"
        if recurring:
            args.append(ev["summary"])
        args.extend(["--cal", calendar_id])
        fields = ("start", "end", "rrule", "description") if recurring else (
            "summary", "start", "end", "description", "color", "location")
        for field in fields:
            if field in ev and (field != "location" or ev[field]):
                args.extend(["--" + field, ev[field]])
        args.extend(["--send-updates", "none"])
        if event_id:
            self.run(args)
            return
        out = self.run(args + ["--json"])
        try:
            row = json.loads(out)
        except (ValueError, TypeError):
            row = {}
            for line in (out or "").splitlines():
                if "ID:" in line:
                    row["id"] = line.split("ID:", 1)[1].strip().rstrip(")")
                elif line.startswith("Link:"):
                    row["htmlLink"] = line[5:].strip()
        return created(row)

    def create_event(self, calendar_id, event_payload):
        return self._write("create", calendar_id, event_payload)

    def update_event(self, calendar_id, event_id, event_payload):
        return self._write("update", calendar_id, event_payload, event_id)

    def create_recurring_event(self, calendar_id, event_payload):
        row = self._write("recurring", calendar_id, event_payload)
        self.update_event(calendar_id, row["id"], {k: event_payload.get(k) for k in ("color", "location")})
        return row


def _body(event):
    data = {"summary": event["summary"], "description": event["description"], "colorId": str(event["color"])}
    for field in ("start", "end"):
        data[field] = {"dateTime": event[field], "timeZone": "Asia/Kuala_Lumpur"}
    if event.get("location"):
        data["location"] = event["location"]
    if event.get("rrule"):
        data["recurrence"] = [event["rrule"]]
    reminders = event.get("reminders")
    # No "reminders" key: the field is left out and Google keeps its default handling (old behavior).
    if reminders == "default":
        data["reminders"] = {"useDefault": True}
    elif isinstance(reminders, list) and reminders:
        data["reminders"] = {"useDefault": False,
                             "overrides": [{"method": "popup", "minutes": int(m)} for m in reminders[:5]]}
    return data


class Native:
    supports_reminders = True

    def _request(self, method, calendar_id, event_id=None, **kwargs):
        url = "https://www.googleapis.com/calendar/v3/calendars/" + quote(calendar_id, safe="") + "/events"
        if event_id:
            url += "/" + quote(event_id, safe="")
        for retry in (False, True):
            token = auth.access_token(force=retry)
            try:
                response = httpx.request(method, url, headers={"Authorization": "Bearer " + token}, timeout=30, **kwargs)
                if response.status_code == 401:
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError:
                raise MoodleError("gcalendar_error", "Calendar request failed. Check access and retry a preview.") from None
            except ValueError:
                raise invalid() from None
        raise auth.auth_error()

    def search_events(self, calendar_id, query="MMU-SYNC-KEY", max_results=250):
        obj = self._request("GET", calendar_id, params={"q": query, "maxResults": max_results, "singleEvents": "false"})
        if not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
            raise invalid()
        return obj

    def create_event(self, calendar_id, event_payload):
        return created(self._request("POST", calendar_id, params={"sendUpdates": "none"}, json=_body(event_payload)))

    def update_event(self, calendar_id, event_id, event_payload):
        row = created(self._request("PATCH", calendar_id, event_id, params={"sendUpdates": "none"}, json=_body(event_payload)))
        if row["id"] != event_id:
            raise invalid()
        return row

    def create_recurring_event(self, calendar_id, event_payload):
        return self.create_event(calendar_id, event_payload)

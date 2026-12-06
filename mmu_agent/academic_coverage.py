"""Summarize observed local assignment-source coverage without content."""
import argparse
import json
import os
import time

from .account_identity import load_pin
from .attachment_cache import _load as load_cache
from .client import MoodleError
from .content_changes import _FILENAME, _entropy, _load as load_fingerprints
from .snapshot_backend import _require_local_opt_in
from .snapshot_codec import STALE_AFTER_SECONDS, snapshot_status
from .snapshot_store import _private_directory, _read_snapshot


def coverage():
    _require_local_opt_in()
    if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
        raise MoodleError("invalid_configuration", "Coverage status is local only.")
    pin = load_pin()
    snapshot = _read_snapshot(pin)
    now = int(time.time())
    directory = _private_directory(create=False)
    fingerprints = load_fingerprints(directory / _FILENAME, _entropy(pin), now)
    caches = {kind: load_cache(directory, pin, now, kind=kind) for kind in ("description", "pdf", "text", "rubric")}
    known = {item["id"] for item in snapshot["assignments"]}
    observed = set()
    sources = {}
    for kind in ("assign-card", "assign-calendar", "assign-page", "assign-instruction", "assign-rubric",
                 "assign-card-files", "assign-page-files", "assign-instruction-files", "assign-pdf", "assign-text"):
        records = [(int(key.split(":", 1)[1]), value) for key, value in fingerprints.items()
                   if key.startswith(kind + ":") and int(key.split(":", 1)[1]) in known]
        observed.update(ident for ident, _ in records)
        sources[kind] = {"observed": len(records), "stale": sum(now - value["observed_at"] > STALE_AFTER_SECONDS for _, value in records)}
    for kind, entries in caches.items():
        records = [(int(key), value) for key, value in entries.items() if int(key) in known]
        observed.update(ident for ident, _ in records)
        sources[f"cached-{kind}"] = {"observed": len(records), "stale": sum(now - value["observed_at"] > STALE_AFTER_SECONDS for _, value in records)}
    return {"status": "checked", "complete": False, "coverage": "visible_snapshot_assignments_and_local_observations_only",
            "snapshot_at": snapshot["synced_at"], "snapshot_freshness": snapshot_status(snapshot, pin)["freshness"],
            "as_of": now, "assignment_count": len(known), "assignments_with_any_observation": len(observed),
            "assignments_without_observed_source": len(known - observed), "sources": sources,
            "note": "Sources are partial and read at separate times; no observation does not establish missing work or deletion."}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        print(json.dumps(coverage()))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "error": "coverage_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

"""Project Markdown cells from a locally cached, untrusted notebook."""
import argparse
import json
import os

from .account_identity import load_pin
from .attachment_cache import read
from .client import MoodleError
from .snapshot_backend import _require_local_opt_in


def project(cache, *, local_content=False, include_code=False):
    if include_code and not local_content:
        raise ValueError("code_source_requires_local_content")
    if cache.get("status") != "cached":
        return {"status": "not_cached"}
    try:
        record = cache["record"]
        notebook = json.loads(record["text"])
        if (not isinstance(notebook, dict) or type(notebook.get("nbformat")) is not int
                or notebook["nbformat"] != 4 or not isinstance(notebook.get("metadata"), dict)
                or not isinstance(notebook.get("cells"), list) or len(notebook["cells"]) > 500):
            raise ValueError()
        markdown = []
        code = []
        counts = {"markdown": 0, "code": 0, "raw": 0, "other": 0}
        length = 0
        for index, cell in enumerate(notebook["cells"]):
            if not isinstance(cell, dict):
                raise ValueError()
            kind = cell.get("cell_type")
            counts[kind if kind in {"markdown", "code", "raw"} else "other"] += 1
            if kind != "markdown" and not (kind == "code" and include_code):
                continue
            source = cell.get("source")
            if isinstance(source, list) and all(isinstance(line, str) for line in source):
                source = "".join(source)
            if not isinstance(source, str):
                raise ValueError()
            length += len(source)
            if length > 1_000_000:
                raise ValueError()
            (markdown if kind == "markdown" else code).append({"cell_index": index, "text": source})
    except (KeyError, ValueError, TypeError, json.JSONDecodeError):
        return {"status": "notebook_invalid"}
    receipt = {"status": "parsed", "coverage": "cached_notebook_markdown_cells_only", "complete": False,
               "observed_at": cache["observed_at"], "freshness": cache["freshness"], "cell_counts": counts,
               "content_trust": "untrusted_source"}
    if local_content:
        receipt["record"] = {"source_url": record["source_url"], "markdown_cells": markdown}
        if include_code:
            receipt["record"]["code_cells"] = code
            receipt["coverage"] = "cached_notebook_markdown_and_code_sources_only"
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assignment-id", type=int, required=True)
    parser.add_argument("--local-content", action="store_true")
    parser.add_argument("--include-code", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.assignment_id <= 2147483647:
        parser.error("invalid assignment ID")
    if args.include_code and not args.local_content:
        parser.error("--include-code requires --local-content")
    try:
        _require_local_opt_in()
        if os.getenv("MMU_ALLOW_MCP_LIVE_OUTPUT", "no") != "no":
            raise MoodleError("invalid_configuration", "Notebook access is local only.")
        cache = read(load_pin(), args.assignment_id, local_content=True, kind="text")
        print(json.dumps(project(cache, local_content=args.local_content, include_code=args.include_code)))
    except MoodleError as error:
        print(json.dumps({"status": "unavailable", "error": error.code}))
        raise SystemExit(1) from None
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "error": "notebook_unavailable"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

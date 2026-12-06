import json

import pytest

from mmu_agent.notebook_content import project


def test_notebook_only_projects_markdown_without_code_or_outputs():
    notebook = {"nbformat": 4, "metadata": {"secret": "metadata secret"}, "cells": [
        {"cell_type": "markdown", "source": ["# Synthetic heading\n", "Instructions"]},
        {"cell_type": "code", "source": ["private code"], "outputs": [{"text": "private output"}]},
        {"cell_type": "markdown", "source": "Second instruction"},
        {"cell_type": "raw", "source": "private raw"},
    ]}
    cache = {"status": "cached", "observed_at": 123, "freshness": "stale",
             "record": {"source_url": "https://example.invalid/source", "text": json.dumps(notebook)}}
    receipt = project(cache)
    assert receipt["cell_counts"] == {"markdown": 2, "code": 1, "raw": 1, "other": 0}
    assert receipt["freshness"] == "stale" and receipt["complete"] is False
    assert "Synthetic heading" not in json.dumps(receipt)
    local = project(cache, local_content=True)
    assert local["record"]["markdown_cells"] == [
        {"cell_index": 0, "text": "# Synthetic heading\nInstructions"},
        {"cell_index": 2, "text": "Second instruction"},
    ]
    assert "private code" not in json.dumps(local)
    assert "private output" not in json.dumps(local)
    assert "metadata secret" not in json.dumps(local)
    with pytest.raises(ValueError, match="code_source_requires_local_content"):
        project(cache, include_code=True)
    with_code = project(cache, local_content=True, include_code=True)
    assert with_code["record"]["code_cells"] == [{"cell_index": 1, "text": "private code"}]
    assert "private output" not in json.dumps(with_code) and "metadata secret" not in json.dumps(with_code)


def test_notebook_rejects_invalid_or_partial_markdown():
    cache = {"status": "cached", "observed_at": 123, "freshness": "fresh",
             "record": {"source_url": "https://example.invalid", "text": "{}"}}
    assert project(cache)["status"] == "notebook_invalid"
    cache["record"]["text"] = json.dumps({"nbformat": 4, "metadata": {}, "cells": [
        {"cell_type": "markdown", "source": ["valid", 42]}]})
    assert project(cache)["status"] == "notebook_invalid"
    assert project({"status": "not_cached"}) == {"status": "not_cached"}

from pathlib import Path

import pytest
import requests

from forgeai.tools.base import ToolContext, ToolError, validate_args
from forgeai.tools.registry import REGISTRY


def test_registry_has_exactly_four_tools() -> None:
    assert set(REGISTRY) == {"csv_lookup", "calculator", "weather", "current_date"}
    for t in REGISTRY.values():
        assert t.description and t.capability_tags and t.args_schema["type"] == "object"


def test_csv_lookup_exact_filter(docs_dir: Path) -> None:
    out = REGISTRY["csv_lookup"].run({"filters": {"Part No": "ab-1003"}}, ToolContext(docs_dir))
    assert out["matched"] == 1 and out["rows"][0]["unit_price"] == "1250.00"


def test_csv_lookup_query_and_columns(docs_dir: Path) -> None:
    out = REGISTRY["csv_lookup"].run({"query": "pump impeller", "columns": ["part_no", "supplier"]},
                                     ToolContext(docs_dir))
    assert out["rows"][0] == {"part_no": "AB-1004", "supplier": "Harbor Spares"}


def test_csv_lookup_unknown_column_is_tool_error(docs_dir: Path) -> None:
    with pytest.raises(ToolError, match="unknown column"):
        REGISTRY["csv_lookup"].run({"filters": {"colour": "red"}}, ToolContext(docs_dir))


def test_arg_validation() -> None:
    schema = REGISTRY["calculator"].args_schema
    with pytest.raises(ToolError):
        validate_args({}, schema)
    with pytest.raises(ToolError):
        validate_args({"expression": 5}, schema)
    with pytest.raises(ToolError):
        validate_args({"expression": "1", "evil": 1}, schema)


def test_current_date(docs_dir: Path) -> None:
    out = REGISTRY["current_date"].run({}, ToolContext(docs_dir))
    assert len(out["date"]) == 10
    with pytest.raises(ToolError):
        REGISTRY["current_date"].run({"timezone": "Mars/Base"}, ToolContext(docs_dir))


def test_weather_timeout_becomes_tool_error(docs_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def boom(*a, **kw):
        seen["timeout"] = kw.get("timeout")
        raise requests.Timeout("slow")

    monkeypatch.setattr(requests, "get", boom)
    with pytest.raises(ToolError, match="unavailable"):
        REGISTRY["weather"].run({"location": "Oslo"}, ToolContext(docs_dir))
    assert seen["timeout"] is not None  # every HTTP call carries a timeout

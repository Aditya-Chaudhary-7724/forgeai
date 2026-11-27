"""Current date/time, optionally in an IANA timezone."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from forgeai.tools.base import Tool, ToolContext, ToolError


def _run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    tz_name = args.get("timezone") or "UTC"
    try:
        tz = ZoneInfo(tz_name) if tz_name != "UTC" else timezone.utc
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolError(f"unknown timezone '{tz_name}'") from exc
    now = datetime.now(tz)
    return {"date": now.date().isoformat(), "weekday": now.strftime("%A"), "time": now.strftime("%H:%M"),
            "timezone": tz_name}


TOOL = Tool(
    name="current_date",
    description="Get today's date, weekday and time. Use for questions about 'today', deadlines or elapsed days.",
    args_schema={"type": "object", "properties": {"timezone": {"type": "string"}}, "additionalProperties": False},
    capability_tags=("date_awareness",),
    fn=_run,
    example_args={},
)

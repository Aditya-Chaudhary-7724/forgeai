"""Tool contract + a tiny JSON-schema argument validator (no extra deps)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from forgeai.config import Settings, get_settings
from forgeai.schemas.agent import ToolConfig


@dataclass
class ToolContext:
    docs_dir: Path
    settings: Settings = field(default_factory=get_settings)
    tool_config: ToolConfig | None = None  # per-agent tool settings from the definition
    agent_name: str = ""  # lets tools recognise the organisation/site name in arguments


class ToolError(Exception):
    """Raised for bad arguments / failed execution; message is shown to the model."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_schema: dict[str, Any]
    capability_tags: tuple[str, ...]
    fn: Callable[[dict[str, Any], ToolContext], Any]
    example_args: dict[str, Any] = field(default_factory=dict)

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "args_schema": self.args_schema,
                "capability_tags": list(self.capability_tags), "example_args": self.example_args}

    def run(self, args: dict[str, Any], ctx: ToolContext) -> Any:
        validate_args(args, self.args_schema)
        return self.fn(args, ctx)


_PY_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,), "number": (int, float), "integer": (int,), "boolean": (bool,),
    "object": (dict,), "array": (list,),
}


def validate_args(args: Any, schema: dict[str, Any]) -> None:
    if not isinstance(args, dict):
        raise ToolError("args must be a JSON object")
    props: dict[str, Any] = schema.get("properties", {})
    for req in schema.get("required", []):
        if req not in args or args[req] in (None, ""):
            raise ToolError(f"missing required argument '{req}'")
    for k, v in args.items():
        if k not in props:
            if schema.get("additionalProperties", True) is False:
                raise ToolError(f"unknown argument '{k}'; allowed: {sorted(props)}")
            continue
        t = props[k].get("type")
        if t and v is not None:
            ok = _PY_TYPES.get(t, (object,))
            if isinstance(v, bool) and t in ("number", "integer"):
                raise ToolError(f"argument '{k}' must be {t}")
            if not isinstance(v, ok):
                raise ToolError(f"argument '{k}' must be {t}, got {type(v).__name__}")

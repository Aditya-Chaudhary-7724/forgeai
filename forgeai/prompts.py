"""Versioned prompt files.

Every prompt lives under ``prompts/<group>/<name>.md`` and looks like::

    <!--
    prompt: intake/questions
    version: 1
    purpose: ...
    inputs: brief, doc_profile
    output_schema: ...
    -->
    ## system
    ...
    ## user
    ... {{brief}} ...

Variables use ``{{name}}`` so JSON braces in examples never collide with
templating. Missing variables raise immediately (no silent empty prompts).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from forgeai.config import get_settings

_HEADER_RE = re.compile(r"^\s*<!--(.*?)-->", re.S)
_SECTION_RE = re.compile(r"^##\s+(system|user)\s*$", re.M | re.I)
_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    header: dict[str, str]
    system: str
    user: str

    @property
    def variables(self) -> set[str]:
        return set(_VAR_RE.findall(self.system)) | set(_VAR_RE.findall(self.user))

    def render(self, **values: object) -> list[dict[str, str]]:
        missing = self.variables - set(values)
        if missing:
            raise PromptError(f"prompt {self.name}: missing variables {sorted(missing)}")

        def sub(text: str) -> str:
            return _VAR_RE.sub(lambda m: str(values[m.group(1)]), text).strip()

        messages = []
        if self.system.strip():
            messages.append({"role": "system", "content": sub(self.system)})
        messages.append({"role": "user", "content": sub(self.user)})
        return messages


def parse_prompt(name: str, text: str) -> Prompt:
    m = _HEADER_RE.match(text)
    if not m:
        raise PromptError(f"prompt {name}: missing <!-- header --> comment")
    header: dict[str, str] = {}
    for line in m.group(1).strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            header[k.strip()] = v.strip()
    for required in ("prompt", "version", "purpose", "inputs", "output_schema"):
        if required not in header:
            raise PromptError(f"prompt {name}: header missing '{required}'")
    body = text[m.end():]
    parts = _SECTION_RE.split(body)
    sections: dict[str, str] = {}
    # parts = [preamble, 'system', text, 'user', text]
    for i in range(1, len(parts) - 1, 2):
        sections[parts[i].lower()] = parts[i + 1]
    if "user" not in sections:
        raise PromptError(f"prompt {name}: missing '## user' section")
    return Prompt(
        name=name,
        version=header["version"],
        header=header,
        system=sections.get("system", ""),
        user=sections["user"],
    )


@lru_cache(maxsize=128)
def _load(prompts_dir: str, name: str) -> Prompt:
    path = Path(prompts_dir) / f"{name}.md"
    if not path.exists():
        raise PromptError(f"prompt file not found: {path}")
    return parse_prompt(name, path.read_text(encoding="utf-8"))


def load_prompt(name: str) -> Prompt:
    return _load(str(get_settings().prompts_dir), name)


def all_prompt_names() -> list[str]:
    root = get_settings().prompts_dir
    return sorted(str(p.relative_to(root).with_suffix("")) for p in root.rglob("*.md"))

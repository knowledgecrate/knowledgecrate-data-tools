"""Server-side validation of tool options against the registry schema."""
from __future__ import annotations

import re
from typing import Any

from app.tools.registry import ToolDef


class OptionError(ValueError):
    pass


_PAGES_RE = re.compile(r"^\s*\d+(\s*-\s*\d+)?(\s*,\s*\d+(\s*-\s*\d+)?)*\s*$")


def parse_pages(spec: str, page_count: int, allow_repeat: bool = False) -> list[int]:
    """'1-3,5' -> [0,1,2,4] (zero-based). Raises OptionError on bad input."""
    if not spec or not _PAGES_RE.match(spec):
        raise OptionError("Invalid page list. Use numbers and ranges like 1-3,5.")
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = (int(x) for x in part.split("-"))
            if a > b:
                raise OptionError(f"Range {a}-{b} is reversed.")
            rng = range(a, b + 1)
        else:
            rng = range(int(part), int(part) + 1)
        for p in rng:
            if p < 1 or p > page_count:
                raise OptionError(f"Page {p} does not exist (document has {page_count} pages).")
            if not allow_repeat and (p - 1) in out:
                raise OptionError(f"Page {p} is listed twice.")
            out.append(p - 1)
            if len(out) > 10000:
                raise OptionError("Too many pages.")
    return out


def show_if_matches(cond: tuple[str, str], value: Any) -> bool:
    want = cond[1]
    return str(value) != want[1:] if want.startswith("!") else str(value) == want


def validate_options(tool: ToolDef, raw: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    allowed = {o.name for o in tool.options}
    unknown = set(raw) - allowed
    if unknown:
        raise OptionError(f"Unknown option(s): {', '.join(sorted(unknown))}")
    for o in tool.options:
        v = raw.get(o.name, o.default)
        if v in (None, "") and o.required:
            raise OptionError(f"'{o.label}' is required.")
        if v in (None, ""):
            clean[o.name] = v
            continue
        if o.type == "select":
            v = str(v)
            if v not in {c[0] for c in o.choices}:
                raise OptionError(f"Invalid value for '{o.label}'.")
        elif o.type == "int":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise OptionError(f"'{o.label}' must be a whole number.") from None
            if (o.min is not None and v < o.min) or (o.max is not None and v > o.max):
                raise OptionError(f"'{o.label}' must be between {o.min} and {o.max}.")
        elif o.type == "bool":
            v = v in (True, "true", "1", 1, "on")
        elif o.type in ("text", "pages", "password", "order"):
            v = str(v)
            if len(v) > (o.max or 500):
                raise OptionError(f"'{o.label}' is too long.")
            if o.type == "password" and o.min and len(v) < o.min:
                raise OptionError(f"'{o.label}' must be at least {o.min} characters.")
            if o.type == "pages" and not _PAGES_RE.match(v):
                raise OptionError(f"'{o.label}': use numbers and ranges like 1-3,5.")
        clean[o.name] = v
    for o in tool.options:  # options that only apply when another option has a given value
        if o.show_if and not show_if_matches(o.show_if, clean.get(o.show_if[0])):
            clean.pop(o.name, None)
    clean.update(tool.preset)
    return clean


SENSITIVE_OPTION_TYPES = {"password"}


def redact(tool: ToolDef, options: dict) -> dict:
    """Copy of options without secrets (for API responses and post-processing storage)."""
    secret_names = {o.name for o in tool.options if o.type in SENSITIVE_OPTION_TYPES}
    return {k: ("***" if k in secret_names else v) for k, v in options.items()}

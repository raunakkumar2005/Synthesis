"""Defensive parsing of JSON produced by language models."""
from __future__ import annotations

import json
import re
from typing import Any


def parse_json_object(text: str | None) -> dict[str, Any] | None:
    """Parse a JSON object, tolerating code fences and surrounding prose."""
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    candidates = [cleaned]
    if match := re.search(r"\{.*\}", cleaned, re.S):
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def as_text(value: Any) -> str:
    """Coerce a model-supplied field to text; lists become paragraphs."""
    if isinstance(value, list):
        return "\n\n".join(filter(None, (as_text(item) for item in value)))
    return "" if value is None else str(value).strip()


def as_text_list(value: Any) -> list[str]:
    return [text for item in value if (text := as_text(item))] if isinstance(value, list) else []

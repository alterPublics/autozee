"""Shared utilities — Python ports of Zeeschuimer's lib.js helpers."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any, Callable


def traverse_data(obj: Any, callback: Callable[[Any, str], Any | None]) -> list[Any]:
    """Recursive object walker — port of Zeeschuimer's traverse_data from lib.js.

    Walks *obj* depth-first. For every (value, key) pair the *callback* is
    called.  If it returns a truthy value that value is collected; otherwise,
    if the value is a dict or list the traversal recurses into it.
    """
    results: list[Any] = []

    def _traverse(obj: Any) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                if value is None:
                    continue
                result = callback(value, key)
                if result:
                    results.append(result)
                elif isinstance(value, (dict, list)):
                    _traverse(value)
        elif isinstance(obj, list):
            for i, value in enumerate(obj):
                if value is None:
                    continue
                result = callback(value, str(i))
                if result:
                    results.append(result)
                elif isinstance(value, (dict, list)):
                    _traverse(value)

    _traverse(obj)
    return results


class _HTMLStripper(HTMLParser):
    """Minimal HTML tag stripper."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def strip_html(html: str) -> str:
    """Remove HTML tags and return plain text."""
    if not html:
        return html
    s = _HTMLStripper()
    s.feed(html)
    return s.get_text()


_HTML_ENTITY_RE = re.compile(r"&(?:#(\d+)|#x([0-9a-fA-F]+)|(\w+));")

_NAMED_ENTITIES = {
    "amp": "&",
    "lt": "<",
    "gt": ">",
    "quot": '"',
    "apos": "'",
    "nbsp": "\u00a0",
}


def decode_html_entities(text: str) -> str:
    """Decode HTML entities (numeric + common named)."""
    def _replace(m: re.Match) -> str:
        if m.group(1):
            return chr(int(m.group(1)))
        if m.group(2):
            return chr(int(m.group(2), 16))
        name = m.group(3)
        return _NAMED_ENTITIES.get(name, m.group(0))

    return _HTML_ENTITY_RE.sub(_replace, text)

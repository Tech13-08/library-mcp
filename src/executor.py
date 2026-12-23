"""Deterministic executor v2: container selector + field selectors."""
import re

from bs4 import BeautifulSoup, Tag

from src.config import FieldLocator, LibraryConfig


class ExecutorError(Exception):
    pass


class LayoutChanged(ExecutorError):
    pass


class EmptyResult(ExecutorError):
    pass


class CaptureTimeout(ExecutorError):
    pass


def _extract(block: Tag, field: FieldLocator) -> str | None:
    el = block.select_one(field.selector)
    if el is None:
        return None
    text = el.get_text(" ", strip=True)
    if field.pattern:
        m = re.search(field.pattern, text)
        return m.group(1) if m and m.groups() else (m.group(0) if m else None)
    return text or None


def run_tool(cfg: LibraryConfig, tool_name: str, html: str) -> list[dict]:
    tool = cfg.tools.get(tool_name)
    if tool is None:
        raise LayoutChanged(f"unknown tool {tool_name}")
    soup = BeautifulSoup(html, "html.parser")
    blocks = soup.select(tool.result["selector"])
    if not blocks:
        raise EmptyResult(f"no result blocks for {tool_name}: {tool.result['selector']}")
    results = []
    for block in blocks:
        row = {}
        for fname, field in tool.fields.items():
            value = _extract(block, field)
            if value is None and field.required:
                excerpt = block.get_text(" ", strip=True)[:200]
                raise LayoutChanged(f"required field '{fname}' not found; block text: {excerpt}")
            row[fname] = value
        results.append(row)
    return results

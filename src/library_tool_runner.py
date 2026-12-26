"""Deterministic tool runner"""

import re

from bs4 import BeautifulSoup, Tag

from src.library_config import FieldConfig, LibraryConfig

CANONICAL_FIELDS = ("title", "author", "call_number", "format", "availability")


class ToolRunnerError(Exception):
    """
    Distinguishes errors from this file apart from other sources
    """

    pass


class LayoutChanged(ToolRunnerError):
    pass


class EmptyResult(ToolRunnerError):
    pass


def _extract(result_el: Tag, field: FieldConfig) -> str | None:
    """Extract one field value from one result element"""
    el = result_el.select_one(field.selector)
    if el is None:
        return None
    text = el.get_text(" ", strip=True)
    if field.pattern:
        m = re.search(field.pattern, text)
        return m.group(1) if m and m.groups() else (m.group(0) if m else None)
    return text or None


def run_tool(cfg: LibraryConfig, tool_name: str, html: str) -> list[dict]:
    """Run one tool against page HTML and return the extracted fields per result element"""
    tool = cfg.tools.get(tool_name)
    if tool is None:
        raise ValueError(f"unknown tool {tool_name}")
    soup = BeautifulSoup(html, "html.parser")
    result_els = soup.select(tool.result_selector)
    if not result_els:
        raise EmptyResult(f"no result elements for {tool_name}: {tool.result_selector}")
    rows = []
    for result_el in result_els:
        row = {name: None for name in CANONICAL_FIELDS}
        for fname, field in tool.fields.items():
            value = _extract(result_el, field)
            if value is None and field.required:
                excerpt = result_el.get_text(" ", strip=True)[:200]
                raise LayoutChanged(
                    f"required field '{fname}' not found; result element text: {excerpt}"
                )
            row[fname] = value
        rows.append(row)
    return rows

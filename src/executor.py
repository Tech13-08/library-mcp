"""Offline executor: config + HTML -> structured results."""

import re

from bs4 import BeautifulSoup, Tag

from src.config import FieldLocator, LibraryConfig


class ExecutorError(Exception):
    pass


class LayoutChanged(ExecutorError):
    """Blocks or a required field missing. Config is probably broken."""


class EmptyResult(ExecutorError):
    """Page parsed fine, zero results. A valid answer, not a failure."""


# Configs use ARIA roles (what a model can observe); HTML uses tags.
ROLE_TAGS = {
    "listitem": "li",
    "link": "a",
    "heading": ["h1", "h2", "h3", "h4"],
    "button": "button",
    "row": "tr",
    "cell": ["td", "th"],
}


def _extract_field(block: Tag, locator: FieldLocator) -> str | None:
    if locator.role:
        tag = ROLE_TAGS.get(locator.role)
        if tag is None:
            raise LayoutChanged(f"unknown role in config: {locator.role}")
        element = block.find(tag)
        return element.get_text(" ", strip=True) if element else None
    if locator.text_pattern:
        for element in block.find_all(True):
            if element.find(True) is not None:
                continue
            match = re.search(locator.text_pattern, element.get_text(" ", strip=True))
            if match:
                return (match.group(1) if match.groups() else match.group(0)).strip()
        return None
    raise LayoutChanged("field locator has neither role nor text_pattern")


def run_tool(cfg: LibraryConfig, tool_name: str, html: str) -> list[dict]:
    if tool_name not in cfg.tools:
        raise LayoutChanged(f"config for {cfg.site} has no tool: {tool_name}")
    tool = cfg.tools[tool_name]
    soup = BeautifulSoup(html, "html.parser")

    result_tag = ROLE_TAGS.get(tool.result.get("role"))
    if result_tag is None:
        raise LayoutChanged(f"unknown result role in config: {tool.result.get('role')}")

    blocks = soup.find_all(result_tag)
    if not blocks:
        raise EmptyResult(f"no result blocks found for {tool_name}")

    results = []
    for block in blocks:
        record = {}
        for field_name, locator in tool.fields.items():
            value = _extract_field(block, locator)
            if value is None and locator.required:
                raise LayoutChanged(
                    f"required field '{field_name}' not found; "
                    f"block text: {block.get_text(' ', strip=True)[:120]}"
                )
            record[field_name] = value
        results.append(record)
    return results

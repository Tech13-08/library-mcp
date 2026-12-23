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

class CaptureTimeout(ExecutorError):
    """Page loaded but expected content never appeared."""

# Configs use ARIA roles (what a model can observe); HTML uses tags.
ROLE_TAGS = {
    "listitem": "li",
    "link": "a",
    "heading": ["h1", "h2", "h3", "h4"],
    "button": "button",
    "row": "tr",
    "cell": ["td", "th"],
}


def _leaves(block: Tag) -> list[Tag]:
    return [
        el
        for el in block.find_all(True)
        if el.find(True) is None
        and el.name not in ("script", "style")
        and el.get_text(" ", strip=True)
    ]


def _extract_field(block: Tag, locator: FieldLocator) -> str | None:
    if locator.role:
        tag = ROLE_TAGS.get(locator.role)
        if tag is None:
            raise LayoutChanged(f"unknown role in config: {locator.role}")
        for element in block.find_all(tag):
            text = element.get_text(" ", strip=True)
            if text:
                return text
        return None
    if locator.label:
        leaves = _leaves(block)
        for i, leaf in enumerate(leaves):
            if leaf.get_text(" ", strip=True).rstrip(":") != locator.label.rstrip(":"):
                continue
            cell = leaf if leaf.name in ("td", "th") else leaf.find_parent(["td", "th"])
            if cell is not None:
                row = cell.find_parent("tr")
                cells = row.find_all(["td", "th"], recursive=False)
                idx = cells.index(cell)
                next_row = row.find_next_sibling("tr")
                if next_row is not None:
                    values = next_row.find_all(["td", "th"], recursive=False)
                    if idx < len(values):
                        return values[idx].get_text(" ", strip=True)
            if i + 1 < len(leaves):
                return leaves[i + 1].get_text(" ", strip=True)
            return None
        return None
    if locator.text_pattern:
        for leaf in _leaves(block):
            match = re.search(locator.text_pattern, leaf.get_text(" ", strip=True))
            if match:
                return (match.group(1) if match.groups() else match.group(0)).strip()
        return None
    raise LayoutChanged("field locator has no role, label, or text_pattern")


def _find_blocks(soup: BeautifulSoup, tool) -> list[Tag]:
    anchor = tool.result.get("anchor_text")
    if anchor:
        blocks = []
        for leaf in _leaves(soup):
            if leaf.get_text(" ", strip=True).rstrip(":") != anchor.rstrip(":"):
                continue
            node = leaf
            while node.parent is not None and node.parent.name not in (
                "body",
                "html",
                "[document]",
            ):
                node = node.parent
                leaves = _leaves(node)
                anchor_idx = leaves.index(leaf)
                has_title_link = any(
                    el.name == "a" and el.get_text(" ", strip=True)
                    for el in leaves[:anchor_idx]
                )
                if has_title_link:
                    break
            if node not in blocks:
                blocks.append(node)
        return blocks
    tag = ROLE_TAGS.get(tool.result.get("role"))
    if tag is None:
        raise LayoutChanged(f"unknown result locator: {tool.result}")
    return soup.find_all(tag)


def run_tool(cfg: LibraryConfig, tool_name: str, html: str) -> list[dict]:
    if tool_name not in cfg.tools:
        raise LayoutChanged(f"config for {cfg.site} has no tool: {tool_name}")
    tool = cfg.tools[tool_name]
    soup = BeautifulSoup(html, "html.parser")

    
    blocks = _find_blocks(soup, tool)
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

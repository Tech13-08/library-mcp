"""Compile-prompt generation and config validation.
"""
from pathlib import Path

from bs4 import BeautifulSoup

from src.capture import fetch_html
from src.config import load_config
from src.executor import run_tool

FENCE = "`" * 3

SCHEMA_RULES = """\
A library config is YAML with this shape:
- site: slug, lowercase with hyphens
- name: human-readable library name
- version: 1
- tools: mapping of tool name to tool config. Required tool: search_catalog.
- Each tool has:
  - url_pattern: search URL with {query} placeholder where the search term goes
  - wait_for: {text_pattern: regex, timeout_ms: int} only if content loads late
  - result: {anchor_text: "Label:"} where the label appears once per result
  - fields: mapping of field name to locator. Required fields: title, availability.
    Optional: author, format, call_number.
- A locator is exactly one of:
  - {role: link, within: result, required: true} for clickable elements
  - {label: "Available:", within: result} when label and value are separate
    elements; the value is the next piece of text after the label
  - {text_pattern: "regex with (capture group)", within: result}
- required: true only for fields present in every result.
- No CSS selectors, no class names. Describe what elements say.
"""


def page_leaf_texts(html: str, limit: int = 200) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    seen = []
    for el in soup.find_all(True):
        if el.name in ("script", "style") or el.find(True) is not None:
            continue
        text = el.get_text(" ", strip=True)
        if text and text not in seen:
            seen.append(text)
    return seen[:limit]


def build_snapshot_prompt(
    name: str, search_url: str, html: str, example_path: str | Path
) -> str:
    leaves = "\n".join(f"- {t}" for t in page_leaf_texts(html))
    example = Path(example_path).read_text()
    return f"""\
You are writing a config file for a library catalog search tool.

Library: {name}
Search results URL the user observed: {search_url}
Replace the search term in that URL with {{query}} for url_pattern.

These are the exact visible texts on the results page, in order:
{leaves}

Rules:
{SCHEMA_RULES}
Use only labels that appear in the list above. If a field has no
label in the list, omit that field. Anchor result blocks on a label
that appears once per result.

Working example for a different library, match shape not values:
{FENCE}yaml
{example}
{FENCE}

Output only the YAML in a code block.
"""


def build_repair_prompt(config_text: str, error: str) -> str:
    return f"""\
This library config failed validation with this error:

{error}

Config:
{FENCE}yaml
{config_text}
{FENCE}

Rules:
{SCHEMA_RULES}
Fix the config and output only the corrected YAML in a code block.
"""


def validate_config(path: str | Path, test_query: str = "Steelheart") -> list[dict]:
    cfg = load_config(path)
    html = fetch_html(cfg, "search_catalog", query=test_query)
    return run_tool(cfg, "search_catalog", html)
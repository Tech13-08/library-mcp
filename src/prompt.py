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
  - wait_for: {text_pattern: regex, timeout_ms: int} only if content loads late. prefer waiting for the anchor label text itself, not a sentence that may split across elements.
  -  result: {anchor_text: "Label:"} label appearing once per result,
  after the title, near availability. Not a header action.
  - fields: mapping of field name to locator. Required fields: title, availability.
    Optional: author, format, call_number.
- A locator is exactly one of:
  - {role: link, within: result, required: true} for clickable elements
  - {label: "Available:", within: result} when label and value are separate
    elements; the value is the next piece of text after the label
  - {text_pattern: "regex with (capture group)", within: result}
- required: true only for fields present in every result.
- No CSS selectors, no class names. Describe what elements say.
- text_pattern must describe the shape of a value, not list observed values. A pattern naming one book's call number is wrong.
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


def build_repair_prompt(config_text: str, error: str, html: str = "") -> str:
    leaves = ""
    if html:
        leaves = "\nVisible texts on the page, in order:\n" + "\n".join(
            f"- {t}" for t in page_leaf_texts(html)
        )
    return f"""\
This library config failed validation with this error:

{error}
{leaves}

Config:
{FENCE}yaml
{config_text}
{FENCE}

Rules:
{SCHEMA_RULES}
The anchor_text must be a label that appears once per result, after
the title, near the availability information. A header action like
"For Later" or "Share" anchors too early and excludes availability.
Fix the config and output only the corrected YAML in a code block.
"""


def validate_config(path: str, test_queries=("Steelheart", "Dune")):
    cfg = load_config(path)
    results = {}
    for q in test_queries:
        html = fetch_html(cfg, "search_catalog", query=q)
        results[q] = run_tool(cfg, "search_catalog", html)
    return results
"""Compile prompt v2: DOM snapshot in, selector config out."""
import pathlib

from src.capture import fetch_html
from src.config import load_config
from src.executor import run_tool
from src.snapshot import snapshot_tree

FENCE = "`" * 3

SCHEMA_RULES = """\
A library config is YAML:
- site: slug, name: human name, version: 2
- tools.search_catalog with:
  - url_pattern: search URL with {query} placeholder
  - wait_for: {selector: "<availability field selector>", timeout_ms: 15000}
  availability often loads after results; wait for it specifically.
  - result: {selector: "<container repeating once per result>"}
  - fields: title required, availability/author/format/call_number optional
    availability field MUST be included (required: false is ok);
    validator checks its coverage across two queries
  - each field: {selector: "<css inside result>", required: true/false}
    optional pattern: regex with one capture group to clean the text
Rules:
- Selectors must use only tag/class names present in the snapshot.
  Never invent a class. Prefer short stable classes, avoid long
  random-looking tokens and positional selectors like nth-child.
- Container selector must match once per result, not the whole list.
- Field selectors are relative to one result container.
- Prefer the class shared across result variants over variant-specific classes.
- pattern describes shape, never lists observed values.
- If snapshot contains no book results, reply CANNOT and stop.
"""

EXAMPLE = """\
site: example-library
name: Example Library
version: 2
tools:
  search_catalog:
    url_pattern: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result: {selector: ".result"}
    fields:
      title:        {selector: "a.title", required: true}
      author:       {selector: ".author"}
      availability: {selector: ".avail", required: true}
"""


def build_snapshot_prompt(name: str, search_url: str, html: str, query: str = "Steelheart") -> str:
    tree = snapshot_tree(html, query)
    return f"""\
Write a config for a library catalog search tool.

Library: {name}
Search results URL observed: {search_url}
Replace the search term with {{query}} for url_pattern.

Pruned DOM snapshot of results page (tag.classes "text", indented):
{tree}

{SCHEMA_RULES}
Example shape only, values are fake:
{FENCE}yaml
{EXAMPLE}{FENCE}
Output only YAML in a code block.
"""


def build_repair_prompt(config_text: str, error: str, html: str = "", query: str = "Steelheart") -> str:
    tree = snapshot_tree(html, query) if html else ""
    return f"""\
This library config failed validation:

{error}

Pruned DOM snapshot:
{tree}

Config:
{FENCE}yaml
{config_text}
{FENCE}

{SCHEMA_RULES}
Fix the config. Output only corrected YAML in a code block.
"""


def validate_config(path: str, test_queries=("Steelheart", "Dune")) -> dict:
    cfg = load_config(path)
    results = {}
    for q in test_queries:
        html = fetch_html(cfg, "search_catalog", query=q)
        results[q] = run_tool(cfg, "search_catalog", html)
    cov = coverage(results)
    if cov.get("availability", 0) < 0.7:
        raise ValueError(f"availability coverage too low: {cov}")
    keywords = ("available", "checked", "shelf", "hold", "due", "copies",
                "on order", "in use", "transit", "lost", "missing")
    values = [r["availability"] for rows in results.values() for r in rows if r.get("availability")]
    sane = sum(1 for v in values if any(k in v.lower() for k in keywords) or v.strip().isdigit() or v.strip().lower() == 'unlimited')
    if values and sane / len(values) < 0.7:
        raise ValueError(f"availability values look wrong: {values[:3]}")
    return results


def coverage(results: dict) -> dict:
    rows = [r for rows_ in results.values() for r in rows_]
    if not rows:
        return {}
    return {
        f: round(sum(1 for r in rows if r.get(f)) / len(rows), 2)
        for f in rows[0]
    }

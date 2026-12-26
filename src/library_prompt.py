"""Compile prompts"""

from src.library_snapshot import snapshot_tree

FENCE = "`" * 3

SCHEMA_RULES = """\
A library config is YAML:
- slug: identifier, name: human name
- tools.search_catalog with:
  - url_template: search URL with {query} placeholder
  - wait_for: {selector: "<availability field selector>", timeout_ms: 15000}
  availability often loads after results; wait for it specifically.
  - result_selector: "<selector matching once per result element>"
  - fields: title required, availability/author/format/call_number optional
    availability field MUST be included (required: false is ok);
    validator checks its coverage across two queries
  - each field: {selector: "<css inside result element>", required: true/false}
    optional pattern: regex with one capture group to clean the text
Rules:
- Selectors must use only tag/class names present in the snapshot.
  Never invent a class. Prefer short stable classes, avoid long
  random-looking tokens and positional selectors like nth-child.
- result_selector must match once per result element, not the whole list.
- Field selectors are relative to one result element.
- Prefer the class shared across result variants over variant-specific classes.
- pattern describes shape, never lists observed values.
- If snapshot contains no book results, reply CANNOT and stop.
"""

EXAMPLE = """\
slug: example-library
name: Example Library
tools:
  search_catalog:
    url_template: "https://example.org/search?q={query}"
    wait_for: {selector: ".result", timeout_ms: 15000}
    result_selector: ".result"
    fields:
      title:        {selector: "a.title", required: true}
      author:       {selector: ".author"}
      availability: {selector: ".avail", required: true}
"""


def build_snapshot_prompt(name: str, search_url: str, html: str, query: str = "Steelheart") -> str:
    """Build prompt asking model to write config from DOM snapshot"""
    tree = snapshot_tree(html, query)
    return f"""\
Write a config for a library catalog search tool.

Library: {name}
Search results URL observed: {search_url}
Replace the search term with {{query}} for url_template.

Pruned DOM snapshot of results page (tag.classes "text", indented):
{tree}

{SCHEMA_RULES}
Example shape only, values are fake:
{FENCE}yaml
{EXAMPLE}{FENCE}
Output only YAML in a code block.
"""


def build_repair_prompt(
    config_text: str, error: str, html: str = "", query: str = "Steelheart"
) -> str:
    """Build prompt asking model to fix config that failed validation"""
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

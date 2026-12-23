import yaml
import re
from pathlib import Path
from dataclasses import dataclass

@dataclass
class FieldLocator:
    role: str | None = None
    text_pattern: str | None = None
    within: str = "result"
    required: bool = False

@dataclass
class ToolConfig:
    url_pattern: str
    wait_for: dict | None
    result: dict
    fields: dict[str, FieldLocator]

@dataclass
class LibraryConfig:
    site: str
    name: str
    version: int
    tools: dict[str, ToolConfig]

class ConfigError(ValueError):
    pass

def load_config(path: str | Path) -> LibraryConfig:
    raw = yaml.safe_load(Path(path).read_text())
    if not raw.get("site"):
        raise ConfigError("config missing required key: site")
    tools = {}
    for tool_name, tool_raw in raw["tools"].items():
        fields = {}
        for field_name, field_raw in tool_raw["fields"].items():
            if unknown_keys := set(field_raw) - {"role", "text_pattern", "within", "required"}:
                raise ConfigError(f"field '{field_name}' has unknown locator key: {unknown_keys.pop()}. Allowed keys: role, text_pattern, within, required.")
            if field_raw.get("text_pattern"):
                try:
                    re.compile(field_raw["text_pattern"])
                except re.error as e:
                    raise ConfigError(f"field '{field_name}' has bad regex in text_pattern: {e}")
            fields[field_name] = FieldLocator(**field_raw)
        if not fields:
            raise ConfigError(f"tool '{tool_name}' has no fields")
        if unknown_placeholders := set(re.findall(r"\{(\w+)\}", tool_raw
["url_pattern"])) - {"query"}:
            raise ConfigError(f"tool '{tool_name}' has unknown placeholder in url_pattern: {unknown_placeholders.pop()}. Allowed placeholders: query.")
        
        tools[tool_name] = ToolConfig(
            url_pattern=tool_raw["url_pattern"],
            wait_for=tool_raw.get("wait_for"),
            result=tool_raw["result"],
            fields=fields,
        )
    return LibraryConfig(
        site=raw["site"],
        name=raw["name"],
        version=raw["version"],
        tools=tools,
    )

#     Missing site (or empty) → "config missing required key: site"
# Empty fields for a tool → "tool 'search_catalog' has no fields"
# Unknown locator key, e.g. someone writes css: ".title" → "field 'title' has unknown locator key: css". Allowed keys: role, text_pattern, within, required.
# Bad regex in text_pattern → try re.compile(pattern), catch re.error, raise naming the field.
# Unknown placeholder in url_pattern → find all {...} with re.findall(r"\{(\w+)\}", url), allowed is just query for search. {isbn} → error naming it.
# Hint for #3: set(field_raw) - {"role", "text_pattern", "within", "required"} gives you the unknown keys.

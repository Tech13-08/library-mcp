"""Library config schema v2: CSS selectors grounded in DOM snapshot."""
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml


class ConfigError(ValueError):
    pass


@dataclass
class FieldLocator:
    selector: str
    pattern: str | None = None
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


def load_config(path: str) -> LibraryConfig:
    raw = yaml.safe_load(Path(path).read_text())
    if not raw.get("site"):
        raise ConfigError("config missing site")
    tools = {}
    for tool_name, tool_raw in (raw.get("tools") or {}).items():
        fields_raw = tool_raw.get("fields") or {}
        if not fields_raw:
            raise ConfigError(f"{tool_name}: fields empty")
        fields = {}
        for fname, fraw in fields_raw.items():
            unknown = set(fraw) - {"selector", "pattern", "required"}
            if unknown:
                raise ConfigError(f"{tool_name}.{fname}: unknown keys {unknown}")
            if not fraw.get("selector"):
                raise ConfigError(f"{tool_name}.{fname}: selector required")
            if fraw.get("pattern"):
                try:
                    re.compile(fraw["pattern"])
                except re.error as e:
                    raise ConfigError(f"{tool_name}.{fname}: bad pattern {e}") from e
            fields[fname] = FieldLocator(**fraw)
        placeholders = set(re.findall(r"\{(\w+)\}", tool_raw["url_pattern"]))
        if placeholders - {"query"}:
            raise ConfigError(f"{tool_name}: unknown placeholders {placeholders}")
        if not (tool_raw.get("result") or {}).get("selector"):
            raise ConfigError(f"{tool_name}: result.selector required")
        for req in ("title",):
            if req not in fields or not fields[req].required:
                raise ConfigError(f"{tool_name}.{req} must exist and be required")
        tools[tool_name] = ToolConfig(
            url_pattern=tool_raw["url_pattern"],
            wait_for=tool_raw.get("wait_for"),
            result=tool_raw["result"],
            fields=fields,
        )
    return LibraryConfig(raw["site"], raw["name"], raw["version"], tools)


def save_config(cfg: LibraryConfig, path: str) -> None:
    Path(path).write_text(yaml.safe_dump(asdict(cfg), sort_keys=False))

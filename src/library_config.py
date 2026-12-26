"""Library config schema"""

import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

LIBRARY_CONFIGS_DIR = Path(__file__).resolve().parents[1] / "library_configs"


class ConfigError(ValueError):
    """
    Distinguishes value errors from this file apart from other sources
    """

    pass


@dataclass
class FieldConfig:
    """
    selector: CSS selector
    pattern: filter on the field's text
    required: can field be empty or not
    """

    selector: str
    pattern: str | None = None
    required: bool = False


@dataclass
class WaitConfig:
    """
    selector: until element of this selector exists
    text_pattern: until element containing this text exists
    timeout_ms: max wait time
    """

    selector: str | None = None
    text_pattern: str | None = None
    timeout_ms: int = 15000


@dataclass
class ToolConfig:
    """
    url_template: URL with value placeholders
    wait_for: what to wait for before this tool runs
    result_selector: selector whose matches
    are exactly the result elements, one match per result
    fields: fields for each result element
    """

    url_template: str
    wait_for: WaitConfig | None
    result_selector: str
    fields: dict[str, FieldConfig]


@dataclass
class LibraryConfig:
    """slug name, library name, tool setups, catalog system for this library"""

    slug: str
    name: str
    tools: dict[str, ToolConfig]
    system: str | None = None


def slugify(name: str) -> str:
    """Library name to URL-safe slug"""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def resolve_library(library: str) -> Path:
    """Resolve exact or partial library slug to config path"""
    requested = slugify(library)
    by_slug = {path.stem: path for path in sorted(LIBRARY_CONFIGS_DIR.glob("*.yaml"))}
    if requested in by_slug:
        return by_slug[requested]
    compact = requested.replace("-", "")
    matches = [
        slug
        for slug in by_slug
        if requested and (requested in slug or compact in slug.replace("-", ""))
    ]
    if len(matches) == 1:
        return by_slug[matches[0]]
    if len(matches) > 1:
        raise ValueError(f"ambiguous library {library!r}, matches: {matches}")
    raise ValueError(f"unknown library {library!r}, configured: {sorted(by_slug)}")


def load_config(path: str) -> LibraryConfig:
    """Load and validate a library config YAML file"""
    raw = yaml.safe_load(Path(path).read_text()) or {}
    unknown = set(raw) - {"slug", "name", "system", "tools"}
    if unknown:
        raise ConfigError(f"unknown config keys: {sorted(unknown)}")
    if not raw.get("slug"):
        raise ConfigError("config missing slug")
    if not raw.get("tools"):
        raise ConfigError("config missing tools")
    return LibraryConfig(
        slug=raw["slug"],
        name=raw.get("name") or raw["slug"],
        tools={name: _load_tool(name, t) for name, t in raw["tools"].items()},
        system=raw.get("system"),
    )


def _load_tool(name: str, raw: dict) -> ToolConfig:
    """Validate one tool's raw YAML and build its ToolConfig"""
    url_template = raw.get("url_template")
    if not url_template:
        raise ConfigError(f"{name}: url_template required")
    placeholders = set(re.findall(r"\{(\w+)\}", url_template))
    if placeholders != {"query"}:
        raise ConfigError(
            f"{name}: url_template placeholders must be {{query}}, got {placeholders}"
        )
    if not raw.get("result_selector"):
        raise ConfigError(f"{name}: result_selector required")
    if not raw.get("fields"):
        raise ConfigError(f"{name}: fields empty")
    fields = {f: _load_field(name, f, r) for f, r in raw["fields"].items()}
    if "title" not in fields or not fields["title"].required:
        raise ConfigError(f"{name}.title must exist and be required")
    return ToolConfig(
        url_template=url_template,
        wait_for=_load_wait(name, raw.get("wait_for")),
        result_selector=raw["result_selector"],
        fields=fields,
    )


def _load_field(tool: str, name: str, raw: dict) -> FieldConfig:
    """Validate one field's raw YAML and build its FieldConfig"""
    unknown = set(raw) - {"selector", "pattern", "required"}
    if unknown:
        raise ConfigError(f"{tool}.{name}: unknown keys {unknown}")
    if not raw.get("selector"):
        raise ConfigError(f"{tool}.{name}: selector required")
    if raw.get("pattern"):
        try:
            re.compile(raw["pattern"])
        except re.error as e:
            raise ConfigError(f"{tool}.{name}: bad pattern {e}") from e
    return FieldConfig(**raw)


def _load_wait(tool: str, raw: dict | None) -> WaitConfig | None:
    """Validate one wait_for's raw YAML and builds its WaitConfig, or None if tool does not wait"""
    if raw is None:
        return None
    unknown = set(raw) - {"selector", "text_pattern", "timeout_ms"}
    if unknown:
        raise ConfigError(f"{tool}.wait_for: unknown keys {unknown}")
    if bool(raw.get("selector")) == bool(raw.get("text_pattern")):
        raise ConfigError(f"{tool}.wait_for: set exactly one of selector/text_pattern")
    if raw.get("text_pattern"):
        try:
            re.compile(raw["text_pattern"])
        except re.error as e:
            raise ConfigError(f"{tool}.wait_for: bad text_pattern {e}") from e
    return WaitConfig(**raw)


def save_config(cfg: LibraryConfig, path: str) -> None:
    """Write a LibraryConfig back to YAML"""
    Path(path).write_text(yaml.safe_dump(asdict(cfg), sort_keys=False))

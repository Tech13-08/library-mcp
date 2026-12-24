"""Set up new library from catalog system template"""

import pathlib
import re
import tempfile

import yaml

from src.capture import fetch_url
from src.detect import detect_system
from src.validate import coverage, validate_config

CONFIGS_DIR = pathlib.Path(__file__).resolve().parents[1] / "configs"
TEMPLATES_DIR = pathlib.Path(__file__).resolve().parents[1] / "templates"


class UnknownSystem(Exception):
    """
    Distinguishes errors for unknown systems apart from other sources
    """

    def __init__(self, html: str):
        super().__init__("unknown catalog system")
        self.html = html


def _config_from_template(name: str, search_url: str, system: str) -> dict:
    """Build library config dict from catalog system template"""
    template = yaml.safe_load((TEMPLATES_DIR / f"{system}.yaml").read_text())
    url_template = search_url.replace("Steelheart", "{query}")
    return {
        "slug": slugify(name),
        "name": name,
        "system": system,
        "tools": {
            tool_name: {"url_template": url_template, **tool}
            for tool_name, tool in template["tools"].items()
        },
    }


def slugify(name: str) -> str:
    """Library name to URL-safe slug"""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _fill_system(cfg: dict) -> None:
    """Fill missing catalog system from page fingerprints"""
    if cfg.get("system"):
        return
    system = None
    try:
        url_template = cfg["tools"]["search_catalog"]["url_template"]
        html = fetch_url(url_template.replace("{query}", "Steelheart"))
        system = detect_system(html)
    except Exception:
        system = None
    cfg["system"] = system or "unknown"
    ordered = {key: cfg[key] for key in ("slug", "name", "system", "tools") if key in cfg}
    ordered.update((key, value) for key, value in cfg.items() if key not in ordered)
    cfg.clear()
    cfg.update(ordered)


def save_validated_config(cfg: dict) -> dict:
    """Validate config live, save the config only if validation passes"""
    slug = cfg.get("slug")
    if not isinstance(slug, str) or not slug or slugify(slug) != slug:
        raise ValueError(f"invalid slug: {slug!r}")

    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(cfg, sort_keys=False)

    with tempfile.NamedTemporaryFile("w", suffix=".tmp", dir=CONFIGS_DIR, delete=False) as tmp:
        tmp.write(text)
        tmp_path = pathlib.Path(tmp.name)

    try:
        results = validate_config(str(tmp_path))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    _fill_system(cfg)
    tmp_path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    final_path = CONFIGS_DIR / f"{slug}.yaml"
    tmp_path.replace(final_path)
    return {
        "path": str(final_path),
        "results": results,
        "coverage": coverage(results),
    }


def setup_from_template(name: str, search_url: str) -> dict:
    """Detect system, build config from template, validate and save"""
    if "Steelheart" not in search_url:
        raise ValueError('search_url must contain test query "Steelheart" as the search term')

    html = fetch_url(search_url)
    system = detect_system(html)
    if system is None:
        raise UnknownSystem(html)

    cfg = _config_from_template(name, search_url, system)
    saved = save_validated_config(cfg)
    return {"slug": cfg["slug"], "system": system, **saved}

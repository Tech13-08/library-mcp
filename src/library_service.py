"""Core library operations shared by CLI and MCP"""

import yaml

from src.library_capture import fetch_html, fetch_url
from src.library_config import LIBRARY_CONFIGS_DIR, load_config, resolve_library, slugify
from src.library_prompt import build_repair_prompt, build_snapshot_prompt
from src.library_setup import UnknownSystem, save_validated_config, setup_from_template
from src.library_snapshot import snapshot_tree
from src.library_tool_runner import run_tool
from src.library_validate import coverage, validate_config


def list_libraries() -> list[dict]:
    """List configured libraries and their catalog system"""
    out = []
    for path in sorted(LIBRARY_CONFIGS_DIR.glob("*.yaml")):
        cfg = load_config(str(path))
        out.append({"slug": cfg.slug, "name": cfg.name, "system": cfg.system or "unknown"})
    return out


def search_catalog(library: str, query: str) -> list[dict]:
    """Search configured library catalog, library is slug from list_libraries, partial slug ok"""
    cfg = load_config(str(resolve_library(library)))
    html = fetch_html(cfg, "search_catalog", query=query)
    return run_tool(cfg, "search_catalog", html)


def setup_library(name: str, search_url: str) -> dict:
    """Set up library from template or return compile prompt for unknown system"""
    try:
        result = setup_from_template(name, search_url)
    except UnknownSystem as e:
        return {
            "status": "unknown_system",
            "prompt": build_snapshot_prompt(name, search_url, e.html),
        }
    return {"status": "configured", **result}


def build_setup_prompt(name: str, search_url: str, query: str = "Steelheart") -> str:
    """Build compile prompt for unknown catalog system"""
    html = fetch_url(search_url)
    tree = snapshot_tree(html, query)
    if len(tree) < 300 or "403" in tree[:200] or "Forbidden" in tree[:200]:
        raise ValueError(f"capture looks blocked or empty:\n{tree[:300]}")
    return build_snapshot_prompt(name, search_url, html, query)


def parse_config(yaml_text: str) -> dict:
    """Parse config YAML into mapping"""
    cfg = yaml.safe_load(yaml_text)
    if not isinstance(cfg, dict):
        raise ValueError("config YAML must be a mapping")
    return cfg


def save_config(yaml_text: str) -> dict:
    """Parse, validate live, and save library config"""
    cfg = parse_config(yaml_text)
    saved = save_validated_config(cfg)
    return {"status": "saved", "slug": cfg["slug"], **saved}


def repair_prompt(config_text: str, cfg, error: Exception, fallback_slug: str) -> tuple[str, str]:
    """Build repair prompt and slug for failed draft config"""
    slug = fallback_slug
    html = ""
    if isinstance(cfg, dict):
        if isinstance(cfg.get("slug"), str) and slugify(cfg["slug"]):
            slug = slugify(cfg["slug"])
        try:
            url_template = cfg["tools"]["search_catalog"]["url_template"]
            if isinstance(url_template, str) and "{query}" in url_template:
                html = fetch_url(url_template.replace("{query}", "Steelheart"))
        except Exception:
            html = ""
    return slug, build_repair_prompt(config_text, str(error), html)


def check_config(path: str) -> dict:
    """Check config health against live catalog"""
    results = validate_config(path)
    return {"results": results, "coverage": coverage(results)}

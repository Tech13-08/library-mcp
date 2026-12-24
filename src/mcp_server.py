"""MCP server exposing library catalog tools to agents"""

import pathlib

import yaml
from mcp.server.mcpserver import MCPServer

from src.capture import fetch_html
from src.config import load_config
from src.prompt import build_snapshot_prompt
from src.setup import UnknownSystem, save_validated_config, setup_from_template, slugify
from src.tool_runner import run_tool

mcp = MCPServer("library-mcp")
CONFIGS_DIR = pathlib.Path(__file__).resolve().parents[1] / "configs"


def _resolve_library(library: str) -> pathlib.Path:
    """Resolve exact or partial library slug to config path"""
    requested = slugify(library)
    by_slug = {path.stem: path for path in sorted(CONFIGS_DIR.glob("*.yaml"))}
    if requested in by_slug:
        return by_slug[requested]
    matches = [slug for slug in by_slug if requested and requested in slug]
    if len(matches) == 1:
        return by_slug[matches[0]]
    if len(matches) > 1:
        raise ValueError(f"ambiguous library {library!r}, matches: {matches}")
    raise ValueError(f"unknown library {library!r}, configured: {sorted(by_slug)}")


@mcp.tool()
def list_libraries() -> list[dict]:
    """List configured libraries and their catalog system"""
    out = []
    for path in sorted(CONFIGS_DIR.glob("*.yaml")):
        cfg = load_config(str(path))
        out.append({"slug": cfg.slug, "name": cfg.name, "system": cfg.system or "unknown"})
    return out


@mcp.tool()
def search_catalog(library: str, query: str) -> list[dict]:
    """Search configured library catalog, library is slug from list_libraries, partial slug ok"""
    cfg = load_config(str(_resolve_library(library)))
    html = fetch_html(cfg, "search_catalog", query=query)
    return run_tool(cfg, "search_catalog", html)


@mcp.tool()
def setup_library(name: str, search_url: str) -> dict:
    """Set up new library from search results URL containing Steelheart
    Known catalog system: config created and validated, no model needed
    Unknown system: returns compile prompt, model writes YAML, then call save_config"""
    try:
        result = setup_from_template(name, search_url)
    except UnknownSystem as e:
        return {
            "status": "unknown_system",
            "prompt": build_snapshot_prompt(name, search_url, e.html),
        }
    return {
        "status": "configured",
        "slug": result["slug"],
        "system": result["system"],
        "coverage": result["coverage"],
    }


@mcp.tool()
def save_config(yaml_text: str) -> dict:
    """Save model-written library config after live validation on two queries
    On failure returns error, fix config and call again"""
    try:
        cfg = yaml.safe_load(yaml_text)
        if not isinstance(cfg, dict):
            raise ValueError("config YAML must be a mapping")
        saved = save_validated_config(cfg)
    except Exception as e:
        return {"status": "invalid", "error": str(e)}
    return {"status": "saved", "slug": cfg["slug"], "coverage": saved["coverage"]}


if __name__ == "__main__":
    mcp.run()

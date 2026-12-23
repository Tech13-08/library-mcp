import pathlib

import yaml
from mcp.server.mcpserver import MCPServer

from src.capture import fetch_html, fetch_url
from src.config import load_config
from src.detect import detect_system
from src.executor import run_tool
from src.prompt import build_snapshot_prompt, coverage, validate_config

mcp = MCPServer("library-mcp")
CONFIGS = pathlib.Path("configs")
TEMPLATES = pathlib.Path("templates")


@mcp.tool()
def list_libraries() -> list[dict]:
    """List configured libraries and their catalog system."""
    out = []
    for path in sorted(CONFIGS.glob("*.yaml")):
        cfg = yaml.safe_load(path.read_text())
        out.append({"site": cfg["site"], "name": cfg["name"],
                    "system": cfg.get("system", "unknown")})
    return out


@mcp.tool()
def search_catalog(library: str, query: str) -> list[dict]:
    """Search a configured library catalog. library is site slug from list_libraries."""
    cfg = load_config(str(CONFIGS / f"{library}.yaml"))
    html = fetch_html(cfg, "search_catalog", query=query)
    return run_tool(cfg, "search_catalog", html)


@mcp.tool()
def setup_library(name: str, search_url: str) -> dict:
    """Set up a new library from a search results URL containing Steelheart.
    Known catalog system: config created and validated, no model needed.
    Unknown system: returns compile prompt, model writes YAML, then call save_config."""
    html = fetch_url(search_url)
    system = detect_system(html)
    if system is None:
        return {"status": "unknown_system",
                "prompt": build_snapshot_prompt(name, search_url, html)}
    template = yaml.safe_load((TEMPLATES / f"{system}.yaml").read_text())
    slug = name.lower().replace(" ", "-")
    cfg = {"site": slug, "name": name, "version": 2, "system": system,
           "tools": {t: {"url_pattern": search_url.replace("Steelheart", "{query}"), **tool}
                     for t, tool in template["tools"].items()}}
    path = CONFIGS / f"{slug}.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    results = validate_config(str(path))
    return {"status": "configured", "site": slug, "system": system,
            "coverage": coverage(results)}


@mcp.tool()
def save_config(yaml_text: str) -> dict:
    """Save a model-written library config after live validation on two queries.
    On failure returns error, fix config and call again."""
    cfg = yaml.safe_load(yaml_text)
    path = CONFIGS / f"{cfg['site']}.yaml"
    path.write_text(yaml_text)
    try:
        results = validate_config(str(path))
    except Exception as e:
        return {"status": "invalid", "error": str(e)}
    return {"status": "saved", "site": cfg["site"], "coverage": coverage(results)}


if __name__ == "__main__":
    mcp.run()

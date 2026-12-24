"""Command line interface for library-mcp"""

import argparse
import pathlib
import time

import yaml

from src.capture import fetch_html, fetch_url
from src.config import load_config
from src.prompt import build_repair_prompt, build_snapshot_prompt
from src.setup import UnknownSystem, save_validated_config, setup_from_template, slugify
from src.snapshot import snapshot_tree
from src.tool_runner import run_tool
from src.validate import coverage, validate_config

DRAFTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "drafts"

CONFIGS_DIR = pathlib.Path(__file__).resolve().parents[1] / "configs"


def _draft_config_text(name: str, search_url: str, query: str, draft_path: pathlib.Path) -> str:
    """Build placeholder draft config text for model output"""
    slug = slugify(name)
    url_template = search_url.replace(query, "{query}") if query in search_url else "TODO"
    cfg = {
        "slug": slug,
        "name": name,
        "tools": {
            "search_catalog": {
                "url_template": url_template,
                "wait_for": {"selector": "TODO", "timeout_ms": 15000},
                "result_selector": "TODO",
                "fields": {
                    "title": {"selector": "TODO", "required": True},
                    "availability": {"selector": "TODO", "required": False},
                },
            }
        },
    }
    header = (
        "# Draft only, not loaded by library-mcp\n"
        "# Replace this whole file with the model-written YAML\n"
        f"# Then run: uv run python -m src.cli save {draft_path}\n"
    )
    return header + yaml.safe_dump(cfg, sort_keys=False)


def _write_repair_prompt(
    config_text: str, cfg, error: Exception, draft_path: pathlib.Path
) -> pathlib.Path:
    """Write repair prompt file for failed draft config"""
    slug = draft_path.stem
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
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    repair_path = DRAFTS_DIR / f"{slug}.repair.txt"
    repair_path.write_text(build_repair_prompt(config_text, str(error), html))
    return repair_path


def cmd_setup(args) -> None:
    """Set up library from template, fallback is printing prompt"""
    start = time.time()
    try:
        result = setup_from_template(args.name, args.search_url)
    except UnknownSystem as e:
        print(build_snapshot_prompt(args.name, args.search_url, e.html))
        return
    print(f"detected: {result['system']}")
    print('test query on the book "Steelheart", first 2 rows:')
    for row in result["results"]["Steelheart"][:2]:
        print(f"  {row}")
    print(f"coverage: {result['coverage']}")
    print(f"model calls: 0, elapsed: {time.time() - start:.1f}s")


def cmd_prompt(args) -> None:
    """Write compile prompt and draft config file for unknown catalog system"""
    html = fetch_url(args.search_url)
    tree = snapshot_tree(html, args.query)
    if len(tree) < 300 or "403" in tree[:200] or "Forbidden" in tree[:200]:
        raise SystemExit(f"capture looks blocked or empty:\n{tree[:300]}")
    prompt = build_snapshot_prompt(args.name, args.search_url, html, args.query)

    slug = slugify(args.name)
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    prompt_path = pathlib.Path(args.out) if args.out else DRAFTS_DIR / f"{slug}.prompt.txt"
    draft_path = DRAFTS_DIR / f"{slug}.yaml"

    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(prompt)
    draft_created = not draft_path.exists()
    if draft_created:
        draft_path.write_text(
            _draft_config_text(args.name, args.search_url, args.query, draft_path)
        )

    print(f"prompt: {prompt_path.resolve()} ({len(prompt)} chars)")
    print(f"draft config: {draft_path.resolve()}" + ("" if draft_created else " (existing, kept)"))
    print("paste prompt into model, paste resulting YAML over draft config")
    print(f"then run: uv run python -m src.cli save {draft_path}")


def cmd_save(args) -> None:
    """Validate draft config live and save it into configs if passes"""
    draft_path = pathlib.Path(args.path)
    try:
        config_text = draft_path.read_text()
    except FileNotFoundError:
        raise SystemExit(f"draft config not found: {draft_path}") from None
    cfg = None
    try:
        cfg = yaml.safe_load(config_text)
        if not isinstance(cfg, dict):
            raise ValueError("config YAML must be a mapping")
        saved = save_validated_config(cfg)
    except Exception as e:
        repair_path = _write_repair_prompt(config_text, cfg, e, draft_path)
        raise SystemExit(
            f"invalid config: {e}\n"
            f"repair prompt: {repair_path.resolve()}\n"
            f"paste repair prompt into model, paste corrected YAML over {draft_path}, "
            f"then run: uv run python -m src.cli save {draft_path}"
        ) from e
    print(f"saved: {saved['path']}")
    print(f"coverage: {saved['coverage']}")


def cmd_search(args) -> None:
    """Search configured library catalog"""
    cfg = load_config(str(CONFIGS_DIR / f"{args.library}.yaml"))
    html = fetch_html(cfg, "search_catalog", query=args.query)
    for row in run_tool(cfg, "search_catalog", html):
        print(row)


def cmd_list(args) -> None:
    """List configured libraries"""
    for path in sorted(CONFIGS_DIR.glob("*.yaml")):
        cfg = load_config(str(path))
        print(f"{cfg.slug}: {cfg.name} ({cfg.system or 'unknown'})")


def cmd_check(args) -> None:
    """Check the health of a config against live catalog"""
    results = validate_config(args.path)
    print(coverage(results))


def main() -> None:
    """Parse subcommand and execute"""
    parser = argparse.ArgumentParser(prog="library-mcp")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup")
    p.add_argument("name")
    p.add_argument("search_url")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("prompt")
    p.add_argument("name")
    p.add_argument("search_url")
    p.add_argument("--query", default="Steelheart")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_prompt)

    p = sub.add_parser("save")
    p.add_argument("path")
    p.set_defaults(func=cmd_save)

    p = sub.add_parser("search")
    p.add_argument("library")
    p.add_argument("query")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("list")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("check")
    p.add_argument("path")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

"""Command line interface for library-mcp"""

import argparse
import pathlib
import time

import yaml

from src import account, service
from src.config import slugify

DRAFTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "drafts"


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
    slug, prompt = service.repair_prompt(config_text, cfg, error, draft_path.stem)
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    repair_path = DRAFTS_DIR / f"{slug}.repair.txt"
    repair_path.write_text(prompt)
    return repair_path


def cmd_setup(args) -> None:
    """Set up library from template, fallback is printing prompt"""
    start = time.time()
    result = service.setup_library(args.name, args.search_url)
    if result["status"] == "unknown_system":
        print(result["prompt"])
        return
    print(f"detected: {result['system']}")
    print('test query on the book "Steelheart", first 2 rows:')
    for row in result["results"]["Steelheart"][:2]:
        print(f"  {row}")
    print(f"coverage: {result['coverage']}")
    print(f"model calls: 0, elapsed: {time.time() - start:.1f}s")


def cmd_prompt(args) -> None:
    """Write compile prompt and draft config file for unknown catalog system"""
    try:
        prompt = service.build_setup_prompt(args.name, args.search_url, args.query)
    except ValueError as e:
        raise SystemExit(str(e)) from e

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
        cfg = service.parse_config(config_text)
        saved = service.save_config(config_text)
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
    for row in service.search_catalog(args.library, args.query):
        print(row)


def cmd_list(args) -> None:
    """List configured libraries"""
    for library in service.list_libraries():
        print(f"{library['slug']}: {library['name']} ({library['system']})")


def cmd_check(args) -> None:
    """Check the health of a config against live catalog"""
    print(service.check_config(args.path)["coverage"])


def cmd_login(args) -> None:
    """Open browser for manual account login"""

    def wait_for_user() -> None:
        input("Log in in your browser, wait for your account page, then press Enter here: ")

    print(account.login(args.library, wait_for_user))


def cmd_account(args) -> None:
    """Check saved account session state"""
    print(account.account_status(args.library))


def cmd_checkouts(args) -> None:
    """List current library checkouts"""
    snapshot = account.account_snapshot(args.library)
    if snapshot["state"] != "logged_in":
        raise SystemExit(f"account state: {snapshot['state']}, run login first")
    for row in snapshot["checkouts"]:
        print(row)


def cmd_holds(args) -> None:
    """Show current library holds summary"""
    snapshot = account.account_snapshot(args.library)
    if snapshot["state"] != "logged_in":
        raise SystemExit(f"account state: {snapshot['state']}, run login first")
    print(snapshot["holds"])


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

    p = sub.add_parser("login")
    p.add_argument("library")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("account")
    p.add_argument("library")
    p.set_defaults(func=cmd_account)

    p = sub.add_parser("checkouts")
    p.add_argument("library")
    p.set_defaults(func=cmd_checkouts)

    p = sub.add_parser("holds")
    p.add_argument("library")
    p.set_defaults(func=cmd_holds)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

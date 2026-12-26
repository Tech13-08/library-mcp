"""Command line interface for library-mcp"""

from pathlib import Path
import argparse
from datetime import date
import pathlib
import time

import yaml

from src import account_actions, account_service as account, account_setup, library_service as service, vault
from src.library_config import slugify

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
    result = account.list_checkouts(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    for row in result["checkouts"]:
        print(row)


def cmd_holds(args) -> None:
    """Show current library holds summary"""
    result = account.list_holds(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    holds = result["holds"]
    print({key: holds[key] for key in ("items_on_hold", "ready_for_pickup")})
    for row in holds.get("rows", []):
        print(row)


def cmd_account_snapshot(args) -> None:
    """Capture redacted account snapshots for manual LLM setup"""
    instructions = {
        "login": "Open the library account login page. Do not enter credentials yet.",
        "account_home": "Log in manually and open the account home page.",
        "checkouts": "Open the checkouts section.",
        "holds": "Open the holds section.",
    }

    def wait_for_stage(stage: str) -> None:
        print(instructions[stage])
        input("Press Enter when ready... ")

    result = account_setup.capture_account_snapshots(args.library, wait_for_stage)
    print(f"snapshots: {result['snapshot_path']}")
    print(f"draft: {result['draft_path']}")
    print(f"prompt: {result['prompt_doc']}")


def cmd_account_save(args) -> None:
    """Validate and save a draft account config"""
    result = account_setup.save_account_draft(
        args.library,
        args.draft,
        expected_checkouts=args.expect_checkouts,
        expected_holds=args.expect_holds,
        expected_title=args.expect_title,
        expected_due=args.expect_due,
    )
    if not result["saved"]:
        print("account config invalid:")
        for error in result["errors"]:
            print(f"- {error}")
        print("paste these errors, the draft YAML, and snapshots into your LLM to repair")
        raise SystemExit(1)
    print(f"saved {result['path']}")
    print(f"checkouts: {result['checkouts']}")
    print(f"holds: {result['holds']}")



def cmd_place_hold(args) -> None:
    """Search candidates or place one hold after confirmation"""
    result = account_actions.search_hold_candidates(args.library, args.query)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    candidates = result["candidates"]
    if args.index is None:
        for candidate in candidates:
            print(candidate)
        print("rerun with --index N to place a hold")
        return
    if args.index < 0 or args.index >= len(candidates):
        raise SystemExit(f"candidate index out of range: {args.index}")
    candidate = candidates[args.index]
    pickup = args.pickup or "default pickup library"
    print(f"place hold: {candidate}")
    print(f"pickup: {pickup}")
    answer = input("Confirm place hold? [y/N] ").strip().lower()
    if answer != "y":
        print("cancelled")
        return
    placed = account_actions.place_hold(
        args.library,
        args.query,
        args.index,
        pickup=args.pickup,
        expected_record_id=candidate["record_id"],
    )
    print(placed)


def cmd_cancel_hold(args) -> None:
    """List holds or cancel one hold after confirmation"""
    result = account.list_holds(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    rows = result["holds"].get("rows", [])
    if args.index is None and not args.title and not args.hold_id:
        for index, row in enumerate(rows):
            print({"index": index, **row})
        print("rerun with --index N, --title TITLE, or --hold-id ID")
        return
    matches = []
    for index, row in enumerate(rows):
        if args.index is not None and index != args.index:
            continue
        if args.title and row.get("title", "").lower() != args.title.lower():
            continue
        if args.hold_id and row.get("hold_id") != args.hold_id:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise SystemExit(f"expected one matching hold, found {len(matches)}")
    print(f"cancel hold: {matches[0]}")
    answer = input("Confirm cancel hold? [y/N] ").strip().lower()
    if answer != "y":
        print("cancelled")
        return
    print(
        account_actions.cancel_hold(
            args.library,
            index=args.index,
            title=args.title,
            hold_id=args.hold_id,
        )
    )


def cmd_edit_pickup(args) -> None:
    """Change one hold pickup library after confirmation"""
    result = account.list_holds(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    rows = result["holds"].get("rows", [])
    matches = []
    for index, row in enumerate(rows):
        if args.index is not None and index != args.index:
            continue
        if args.title and row.get("title", "").lower() != args.title.lower():
            continue
        if args.hold_id and row.get("hold_id") != args.hold_id:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise SystemExit(f"expected one matching hold, found {len(matches)}")
    print(f"edit pickup: {matches[0]}")
    print(f"new pickup: {args.pickup}")
    answer = input("Confirm edit pickup? [y/N] ").strip().lower()
    if answer != "y":
        print("cancelled")
        return
    print(
        account_actions.edit_hold_pickup(
            args.library,
            args.pickup,
            index=args.index,
            title=args.title,
            hold_id=args.hold_id,
        )
    )


def cmd_suspend_hold(args) -> None:
    """Suspend one hold after confirmation"""
    result = account.list_holds(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    rows = result["holds"].get("rows", [])
    matches = []
    for index, row in enumerate(rows):
        if args.index is not None and index != args.index:
            continue
        if args.title and row.get("title", "").lower() != args.title.lower():
            continue
        if args.hold_id and row.get("hold_id") != args.hold_id:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise SystemExit(f"expected one matching hold, found {len(matches)}")
    print(f"suspend hold: {matches[0]}")
    print(f"dates: {args.start} to {args.end}")
    answer = input("Confirm suspend hold? [y/N] ").strip().lower()
    if answer != "y":
        print("cancelled")
        return
    print(
        account_actions.suspend_hold(
            args.library,
            date.fromisoformat(args.start),
            date.fromisoformat(args.end),
            index=args.index,
            title=args.title,
            hold_id=args.hold_id,
        )
    )


def cmd_unsuspend_hold(args) -> None:
    """Cancel one hold suspension after confirmation"""
    result = account.list_holds(args.library)
    if result["state"] != "logged_in":
        raise SystemExit(f"account state: {result['state']}, run login first")
    rows = result["holds"].get("rows", [])
    matches = []
    for index, row in enumerate(rows):
        if args.index is not None and index != args.index:
            continue
        if args.title and row.get("title", "").lower() != args.title.lower():
            continue
        if args.hold_id and row.get("hold_id") != args.hold_id:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise SystemExit(f"expected one matching hold, found {len(matches)}")
    print(f"unsuspend hold: {matches[0]}")
    answer = input("Confirm unsuspend hold? [y/N] ").strip().lower()
    if answer != "y":
        print("cancelled")
        return
    print(
        account_actions.unsuspend_hold(
            args.library,
            index=args.index,
            title=args.title,
            hold_id=args.hold_id,
        )
    )


def cmd_credentials_set(args) -> None:
    """Store encrypted credentials for one library"""
    import getpass

    from src.library_config import load_config, resolve_library

    public = load_config(str(resolve_library(args.library)))
    username = getpass.getpass("Library card / username: ")
    password = getpass.getpass("PIN / password: ")
    if not username or not password:
        raise SystemExit("username and password are required")
    vault.set_credentials(public.slug, username, password)
    print(f"stored encrypted credentials for {public.slug}")


def cmd_credentials_list(args) -> None:
    """List libraries with stored credentials"""
    for slug in vault.list_credentials():
        print(slug)


def cmd_credentials_remove(args) -> None:
    """Remove stored credentials for one library"""
    from src.library_config import load_config, resolve_library

    public = load_config(str(resolve_library(args.library)))
    removed = vault.remove_credentials(public.slug)
    print(f"removed credentials for {public.slug}" if removed else "no credentials stored")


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

    p = sub.add_parser("account-snapshot")
    p.add_argument("library")
    p.set_defaults(func=cmd_account_snapshot)

    p = sub.add_parser("account-save")
    p.add_argument("library")
    p.add_argument("draft")
    p.add_argument("--expect-checkouts", type=int)
    p.add_argument("--expect-holds", type=int)
    p.add_argument("--expect-title")
    p.add_argument("--expect-due")
    p.set_defaults(func=cmd_account_save)


    p = sub.add_parser("place-hold")
    p.add_argument("library")
    p.add_argument("query")
    p.add_argument("--index", type=int)
    p.add_argument("--pickup")
    p.set_defaults(func=cmd_place_hold)

    p = sub.add_parser("cancel-hold")
    p.add_argument("library")
    p.add_argument("--index", type=int)
    p.add_argument("--title")
    p.add_argument("--hold-id")
    p.set_defaults(func=cmd_cancel_hold)

    p = sub.add_parser("edit-pickup")
    p.add_argument("library")
    p.add_argument("pickup")
    p.add_argument("--index", type=int)
    p.add_argument("--title")
    p.add_argument("--hold-id")
    p.set_defaults(func=cmd_edit_pickup)

    p = sub.add_parser("suspend-hold")
    p.add_argument("library")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--index", type=int)
    p.add_argument("--title")
    p.add_argument("--hold-id")
    p.set_defaults(func=cmd_suspend_hold)

    p = sub.add_parser("unsuspend-hold")
    p.add_argument("library")
    p.add_argument("--index", type=int)
    p.add_argument("--title")
    p.add_argument("--hold-id")
    p.set_defaults(func=cmd_unsuspend_hold)

    p = sub.add_parser("credentials")
    cred_sub = p.add_subparsers(dest="credentials_command", required=True)
    cp = cred_sub.add_parser("set")
    cp.add_argument("library")
    cp.set_defaults(func=cmd_credentials_set)
    cp = cred_sub.add_parser("list")
    cp.set_defaults(func=cmd_credentials_list)
    cp = cred_sub.add_parser("remove")
    cp.add_argument("library")
    cp.set_defaults(func=cmd_credentials_remove)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

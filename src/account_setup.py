"""Library account setup workflow"""

import pathlib

from playwright.sync_api import sync_playwright

from src import account_prompt
from src.account_browser import DEFAULT_CDP_URL, save_session
from src.account_validation import save_account_config
from src.config import load_config, resolve_library

ROOT = pathlib.Path(__file__).resolve().parents[1]
DRAFTS_DIR = ROOT / "drafts"


def capture_account_prompt(
    library: str,
    wait_for_stage,
    cdp_url: str = DEFAULT_CDP_URL,
) -> dict:
    """Capture redacted account snapshots from a real browser over CDP"""
    public = load_config(str(resolve_library(library)))

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            raise ValueError(
                f"could not connect to browser at {cdp_url}, "
                "launch Chrome or Edge with --remote-debugging-port=9222 first"
            ) from e
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()

        snapshots = {}
        for stage in ("login", "account_home", "checkouts", "holds"):
            wait_for_stage(stage)
            snapshots[stage] = account_prompt.account_snapshot_tree(page.content())
            if stage == "account_home":
                save_session(context, public.slug, page.url)

    DRAFTS_DIR.mkdir(exist_ok=True)
    prompt_path = DRAFTS_DIR / f"{public.slug}-account-prompt.md"
    draft_path = DRAFTS_DIR / f"{public.slug}-account.yaml"
    prompt_path.write_text(
        account_prompt.build_account_prompt(
            public.name,
            public.slug,
            public.system or "unknown",
            snapshots,
        )
    )
    if not draft_path.exists():
        draft_path.write_text("# paste model YAML here\n")
    return {"prompt_path": str(prompt_path), "draft_path": str(draft_path)}


def save_account_draft(
    library: str,
    draft_path: str,
    expected_checkouts: int | None = None,
    expected_holds: int | None = None,
    expected_title: str | None = None,
    expected_due: str | None = None,
) -> dict:
    """Validate account draft and write repair prompt on failure"""
    public = load_config(str(resolve_library(library)))
    result = save_account_config(
        library,
        draft_path,
        expected_checkouts=expected_checkouts,
        expected_holds=expected_holds,
        expected_title=expected_title,
        expected_due=expected_due,
    )
    if result["saved"]:
        return result

    DRAFTS_DIR.mkdir(exist_ok=True)
    repair_path = DRAFTS_DIR / f"{public.slug}-account-repair.md"
    repair_path.write_text(
        account_prompt.build_account_repair_prompt(
            result["previous_yaml"],
            result["errors"],
            result["snapshots"],
        )
    )
    return {**result, "repair_path": str(repair_path)}

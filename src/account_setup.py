"""Library account setup validation"""

import pathlib
import re

import yaml

from src import account_prompt
from src.account_browser import _headless_context, _open_logged_in_page, save_session
from src.account_config import ACCOUNT_CONFIGS_DIR, AccountConfig, account_config_from_raw
from src.account_extract import _read_checkouts, _read_holds
from src.config import load_config, resolve_library


def validate_account_config(
    cfg: AccountConfig,
    expected_checkouts: int | None = None,
    expected_holds: int | None = None,
    expected_title: str | None = None,
    expected_due: str | None = None,
) -> dict:
    """Validate account selectors against the saved session"""
    errors: list[str] = []
    snapshots: dict[str, str] = {}
    checkouts: list[dict] = []
    holds = None

    with _headless_context(cfg) as context:
        page, state = _open_logged_in_page(context, cfg, save_on_login=False)
        snapshots["account_home"] = account_prompt.account_snapshot_tree(page.content())
        if state["state"] != "logged_in":
            errors.append(f"account state is {state['state']}, expected logged_in")
            return {
                "valid": False,
                "errors": errors,
                "checkouts": [],
                "holds": None,
                "snapshots": snapshots,
            }

        try:
            checkouts = _read_checkouts(page, cfg, snapshots)
        except Exception as e:
            errors.append(f"checkouts extraction failed: {type(e).__name__}: {e}")

        try:
            holds = _read_holds(page, cfg, snapshots)
        except Exception as e:
            errors.append(f"holds extraction failed: {type(e).__name__}: {e}")

        for i, row in enumerate(checkouts):
            if not row.get("title"):
                errors.append(f"checkout row {i} missing title")
            if not row.get("due_date"):
                errors.append(f"checkout row {i} missing due_date")
            elif not re.search(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}", row["due_date"]):
                errors.append(f"checkout row {i} due_date looks invalid: {row['due_date']}")
        if expected_checkouts is not None and len(checkouts) != expected_checkouts:
            errors.append(f"expected {expected_checkouts} checkouts, parsed {len(checkouts)}")
        if holds is not None:
            if holds["items_on_hold"] is None:
                errors.append("holds items_on_hold count not parsed")
            if holds["ready_for_pickup"] is None:
                errors.append("holds ready_for_pickup count not parsed")
        if expected_holds is not None and (
            not holds or holds["items_on_hold"] != expected_holds
        ):
            errors.append(f"expected {expected_holds} holds, parsed {holds}")
        if expected_title and not any(
            expected_title.lower() in (row.get("title") or "").lower() for row in checkouts
        ):
            errors.append(f"expected checkout title containing {expected_title!r}")
        if expected_due and not any(row.get("due_date") == expected_due for row in checkouts):
            errors.append(f"expected checkout due_date {expected_due!r}")

        if not errors:
            save_session(context, cfg.slug, cfg.account_url)
        return {
            "valid": not errors,
            "errors": errors,
            "checkouts": checkouts,
            "holds": holds,
            "snapshots": snapshots,
        }


def save_account_config(
    library: str,
    draft_path: str,
    expected_checkouts: int | None = None,
    expected_holds: int | None = None,
    expected_title: str | None = None,
    expected_due: str | None = None,
) -> dict:
    """Validate draft account YAML and save it only if it works live"""
    public = load_config(str(resolve_library(library)))
    draft = pathlib.Path(draft_path)
    previous_yaml = draft.read_text()
    raw = yaml.safe_load(previous_yaml) or {}
    if not isinstance(raw, dict):
        return {
            "saved": False,
            "errors": ["draft YAML must be a mapping"],
            "previous_yaml": previous_yaml,
            "snapshots": {},
        }

    try:
        cfg = account_config_from_raw(public, raw)
    except Exception as e:
        return {
            "saved": False,
            "errors": [f"schema error: {e}"],
            "previous_yaml": previous_yaml,
            "snapshots": {},
        }

    result = validate_account_config(
        cfg,
        expected_checkouts=expected_checkouts,
        expected_holds=expected_holds,
        expected_title=expected_title,
        expected_due=expected_due,
    )
    if not result["valid"]:
        return {"saved": False, "previous_yaml": previous_yaml, **result}

    ACCOUNT_CONFIGS_DIR.mkdir(exist_ok=True)
    path = ACCOUNT_CONFIGS_DIR / f"{public.slug}.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    return {"saved": True, "path": str(path), "previous_yaml": previous_yaml, **result}

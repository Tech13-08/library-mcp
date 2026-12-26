"""Read-only library account sessions"""

from contextlib import contextmanager

from src.account_browser import (
    DEFAULT_CDP_URL,
    _account_result,
    _headless_context,
    _open_logged_in_page,
    classify_state,
    filter_storage_state,
    login,
    login_with_credentials,
    save_session,
    session_path,
)
from src.account_config import AccountConfig, account_config_from_raw, load_account_config
from src.account_extract import _read_checkouts, _read_holds, parse_checkouts_html, parse_holds_summary
from src.account_validation import save_account_config, validate_account_config

__all__ = [
    "DEFAULT_CDP_URL",
    "AccountConfig",
    "account_config_from_raw",
    "account_snapshot",
    "account_status",
    "classify_state",
    "filter_storage_state",
    "list_checkouts",
    "list_holds",
    "load_account_config",
    "login",
    "login_with_credentials",
    "parse_checkouts_html",
    "parse_holds_summary",
    "save_account_config",
    "save_session",
    "session_path",
    "validate_account_config",
]


@contextmanager
def _logged_in_account(library: str):
    """Open one account page with session or vault login"""
    cfg = load_account_config(library)
    with _headless_context(cfg) as context:
        page, state = _open_logged_in_page(context, cfg)
        yield cfg, page, state


def account_status(library: str) -> dict:
    """Check whether the saved account session is still logged in"""
    with _logged_in_account(library) as (cfg, _, state):
        return _account_result(cfg, state)


def list_checkouts(library: str) -> dict:
    """List current library checkouts"""
    with _logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, checkouts=[])
        return _account_result(cfg, state, checkouts=_read_checkouts(page, cfg))


def list_holds(library: str) -> dict:
    """Show current library holds summary"""
    with _logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, holds=None)

        holds = {"items_on_hold": None, "ready_for_pickup": None}
        for _ in range(3):
            holds = _read_holds(page, cfg)
            if holds["items_on_hold"] is not None:
                break
            page.wait_for_timeout(1000)
        return _account_result(cfg, state, holds=holds)


def account_snapshot(library: str) -> dict:
    """Read checkouts and holds summary from the saved account session"""
    with _logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, checkouts=[], holds=None)

        checkouts = _read_checkouts(page, cfg)
        holds = {"items_on_hold": None, "ready_for_pickup": None}
        for _ in range(3):
            holds = _read_holds(page, cfg)
            if holds["items_on_hold"] is not None:
                break
            page.wait_for_timeout(1000)

        return _account_result(cfg, state, checkouts=checkouts, holds=holds)

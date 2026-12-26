"""Read-only library account sessions"""

import json
import pathlib
import re
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlparse

import yaml
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from src import account_prompt, vault
from src.capture import SETTLE_MS, USER_AGENT
from src.config import load_config, resolve_library, slugify

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACCOUNT_CONFIGS_DIR = ROOT / "account_configs"
SESSION_ROOT = ROOT / ".library-mcp" / "sessions"
DEFAULT_CDP_URL = "http://127.0.0.1:9222"


@dataclass
class AccountConfig:
    """
    slug: library slug
    name: library name
    system: catalog system
    account_url: account page URL
    open_selector: selector that opens login or account page
    username_selector: login username field selector
    password_selector: login password field selector
    submit_selector: login submit selector
    logged_in_texts: visible account page markers
    tabs: tab selectors by account section
    checkouts: checkout table extraction config
    holds: holds panel extraction config
    """

    slug: str
    name: str
    system: str
    account_url: str
    open_selector: str | None
    username_selector: str
    password_selector: str
    submit_selector: str
    logged_in_texts: list[str]
    tabs: dict
    checkouts: dict
    holds: dict


def load_account_config(library: str) -> AccountConfig:
    """Load account config linked to a public library config by slug"""
    public = load_config(str(resolve_library(library)))
    path = ACCOUNT_CONFIGS_DIR / f"{public.slug}.yaml"
    if not path.exists():
        raise ValueError(f"account not configured for {public.slug}")

    return account_config_from_raw(public, yaml.safe_load(path.read_text()) or {})


def account_config_from_raw(public, raw: dict) -> AccountConfig:
    """Build account config from parsed YAML"""
    unknown = set(raw) - {"account_url", "login", "logged_in_texts", "tabs", "checkouts", "holds"}
    if unknown:
        raise ValueError(f"unknown account config keys: {sorted(unknown)}")

    login = raw.get("login") or {}
    unknown_login = set(login) - {
        "open_selector",
        "username_selector",
        "password_selector",
        "submit_selector",
    }
    if unknown_login:
        raise ValueError(f"unknown login config keys: {sorted(unknown_login)}")

    account_fields = {
        "account_url": raw.get("account_url"),
        "open_selector": login.get("open_selector"),
        "username_selector": login.get("username_selector"),
        "password_selector": login.get("password_selector"),
        "submit_selector": login.get("submit_selector"),
        "logged_in_texts": raw.get("logged_in_texts"),
        "tabs": raw.get("tabs"),
        "checkouts": raw.get("checkouts"),
        "holds": raw.get("holds"),
    }
    missing = [key for key, value in account_fields.items() if not value and key != "open_selector"]
    if missing:
        raise ValueError(f"account config missing: {missing}")
    if not account_fields["account_url"].startswith("https://"):
        raise ValueError("account_url must use https")
    if not isinstance(account_fields["logged_in_texts"], list):
        raise ValueError("logged_in_texts must be a list")

    return AccountConfig(
        slug=public.slug,
        name=public.name,
        system=public.system or "unknown",
        **account_fields,
    )


def session_path(slug: str) -> pathlib.Path:
    """Local storage state path for one library account"""
    return SESSION_ROOT / f"{slugify(slug)}.json"


def classify_state(password_visible: bool, body_text: str, logged_in_texts: list[str]) -> dict:
    """Classify account page state from login field and visible markers"""
    if password_visible:
        return {"state": "login_required", "markers": []}
    lowered = body_text.lower()
    markers = [text for text in logged_in_texts if text.lower() in lowered]
    if "log out" in [marker.lower() for marker in markers] or len(markers) >= 2:
        return {"state": "logged_in", "markers": markers}
    return {"state": "unknown", "markers": markers}


def filter_storage_state(state: dict, account_url: str) -> dict:
    """Keep only cookies and origins for the account host"""
    host = urlparse(account_url).hostname or ""

    def host_matches(domain: str) -> bool:
        domain = domain.lstrip(".").lower()
        return host == domain or host.endswith(f".{domain}")

    return {
        "cookies": [
            cookie for cookie in state.get("cookies", []) if host_matches(cookie.get("domain", ""))
        ],
        "origins": [
            origin
            for origin in state.get("origins", [])
            if host_matches(urlparse(origin.get("origin", "")).hostname or "")
        ],
    }


def save_session(context, slug: str, account_url: str) -> pathlib.Path:
    """Save filtered storage state for one account"""
    path = session_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    state = filter_storage_state(context.storage_state(), account_url)
    path.write_text(json.dumps(state))
    path.chmod(0o600)
    return path


def _page_state(page, cfg: AccountConfig) -> dict:
    """Read account state from the current page"""
    try:
        password_visible = page.locator(cfg.password_selector).first.is_visible(timeout=1000)
    except Exception:
        password_visible = False
    body_text = page.locator("body").inner_text(timeout=5000)
    return classify_state(password_visible, body_text, cfg.logged_in_texts)


def _open_account_page(context, cfg: AccountConfig):
    """Open account page in an existing browser context"""
    page = context.pages[0] if context.pages else context.new_page()
    for attempt in range(2):
        try:
            page.goto(cfg.account_url, wait_until="domcontentloaded")
            break
        except Exception:
            if attempt == 1:
                raise
            page.wait_for_timeout(SETTLE_MS)
    page.wait_for_timeout(SETTLE_MS)
    if cfg.open_selector and _page_state(page, cfg)["state"] == "unknown":
        opener = page.locator(cfg.open_selector).first
        try:
            if opener.is_visible(timeout=1000):
                opener.click()
                page.wait_for_timeout(SETTLE_MS)
        except Exception:
            pass
    return page


def _submit_credentials(page, cfg: AccountConfig, credentials: dict) -> dict:
    """Fill and submit the login form on an open account page"""
    page.locator(cfg.username_selector).first.fill(credentials["username"])
    page.locator(cfg.password_selector).first.fill(credentials["password"])
    page.locator(cfg.submit_selector).first.click()
    page.wait_for_timeout(SETTLE_MS)
    return _page_state(page, cfg)


@contextmanager
def _headless_context(cfg: AccountConfig, use_session: bool = True):
    """Open a headless browser context for one account"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            kwargs = {"user_agent": USER_AGENT}
            path = session_path(cfg.slug)
            if use_session and path.exists():
                kwargs["storage_state"] = str(path)
            yield browser.new_context(**kwargs)
        finally:
            browser.close()


def _open_logged_in_page(
    context,
    cfg: AccountConfig,
    save_on_login: bool = True,
    raise_credential_errors: bool = False,
):
    """Open account page, using saved session first and vault credentials second"""
    page = _open_account_page(context, cfg)
    state = _page_state(page, cfg)
    if state["state"] != "logged_in":
        credentials = vault.get_credentials(cfg.slug)
        if credentials is not None:
            try:
                state = _submit_credentials(page, cfg, credentials)
            except Exception:
                if raise_credential_errors:
                    raise
    if state["state"] == "logged_in" and save_on_login:
        save_session(context, cfg.slug, cfg.account_url)
    return page, state


def _account_result(cfg: AccountConfig, state: dict, **extra) -> dict:
    """Build account result dict"""
    return {"slug": cfg.slug, "session": str(session_path(cfg.slug)), **state, **extra}


def login(library: str, wait_for_user, cdp_url: str = DEFAULT_CDP_URL) -> dict:
    """Attach to a real browser over CDP, wait for manual login, save session"""
    cfg = load_account_config(library)

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            raise ValueError(
                f"could not connect to browser at {cdp_url}, "
                "launch Chrome or Edge with --remote-debugging-port=9222 first"
            ) from e
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = _open_account_page(context, cfg)
        state = _page_state(page, cfg)
        if state["state"] != "logged_in":
            page.locator(cfg.username_selector).first.wait_for(state="visible", timeout=15000)
            wait_for_user()
            page.wait_for_timeout(SETTLE_MS)
            state = _page_state(page, cfg)
        if state["state"] == "logged_in":
            save_session(context, cfg.slug, cfg.account_url)
        return _account_result(cfg, state)


def login_with_credentials(library: str) -> dict:
    """Log in headlessly with encrypted local credentials and save session"""
    cfg = load_account_config(library)
    if vault.get_credentials(cfg.slug) is None:
        return _account_result(cfg, {"state": "login_required", "markers": []})

    with _headless_context(cfg, use_session=False) as context:
        _, state = _open_logged_in_page(context, cfg, raise_credential_errors=True)
        return _account_result(cfg, state)


def account_status(library: str) -> dict:
    """Check whether the saved account session is still logged in"""
    cfg = load_account_config(library)
    with _headless_context(cfg) as context:
        _, state = _open_logged_in_page(context, cfg)
        return _account_result(cfg, state)


def _clean_text(value: str) -> str:
    """Collapse whitespace in extracted text"""
    return " ".join(value.split())


def parse_checkouts_html(html: str, cfg: AccountConfig) -> list[dict]:
    """Parse checkout rows from account page HTML"""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(cfg.checkouts["table_selector"])
    if table is None:
        return []

    rows = []
    for row_el in table.select(cfg.checkouts["row_selector"]):
        row = {}
        for name, field in cfg.checkouts["fields"].items():
            el = row_el.select_one(field["selector"])
            value = _clean_text(el.get_text(" ", strip=True)) if el else None
            pattern = field.get("pattern")
            if value and pattern:
                match = re.search(pattern, value)
                value = match.group(1) if match and match.groups() else None
            if name == "renew_count" and value and value.isdigit():
                value = int(value)
            row[name] = value if value not in ("", None) else None
        rows.append(row)
    return rows


def parse_holds_summary(
    text: str,
    items_label: str = "Items on Hold",
    ready_label: str = "Ready for Pickup",
) -> dict:
    """Parse holds counts from account panel text"""

    def count(label: str) -> int | None:
        match = re.search(rf"{re.escape(label)}:\s*(\d+)", text)
        return int(match.group(1)) if match else None

    return {
        "items_on_hold": count(items_label),
        "ready_for_pickup": count(ready_label),
    }


def _open_tab(page, cfg: AccountConfig, name: str) -> None:
    """Open one account tab"""
    locator = page.locator(cfg.tabs[name]).first
    try:
        locator.wait_for(state="attached", timeout=5000)
    except Exception:
        page.goto(cfg.account_url, wait_until="domcontentloaded")
        page.wait_for_timeout(SETTLE_MS)
        locator = page.locator(cfg.tabs[name]).first
        locator.wait_for(state="attached", timeout=10000)
    try:
        locator.click(timeout=3000)
    except Exception:
        locator.evaluate("element => element.click()", timeout=5000)
    page.wait_for_timeout(SETTLE_MS)


def _read_checkouts(page, cfg: AccountConfig, snapshots: dict | None = None) -> list[dict]:
    """Read checkouts from an open logged-in account page"""
    _open_tab(page, cfg, "checkouts")
    html = page.content()
    if snapshots is not None:
        snapshots["checkouts"] = account_prompt.account_snapshot_tree(html)
    return parse_checkouts_html(html, cfg)


def _read_holds(page, cfg: AccountConfig, snapshots: dict | None = None) -> dict:
    """Read holds summary from an open logged-in account page"""
    _open_tab(page, cfg, "holds")
    if snapshots is not None:
        snapshots["holds"] = account_prompt.account_snapshot_tree(page.content())
    holds_text = page.locator(cfg.holds["panel_selector"]).inner_text(timeout=5000)
    return parse_holds_summary(
        holds_text,
        cfg.holds.get("items_label", "Items on Hold"),
        cfg.holds.get("ready_label", "Ready for Pickup"),
    )


def account_snapshot(library: str) -> dict:
    """Read checkouts and holds summary from the saved account session"""
    cfg = load_account_config(library)
    with _headless_context(cfg) as context:
        page, state = _open_logged_in_page(context, cfg)
        if state["state"] != "logged_in":
            return _account_result(cfg, state, checkouts=[], holds=None)

        checkouts = []
        holds = {"items_on_hold": None, "ready_for_pickup": None}
        for _ in range(3):
            checkouts = _read_checkouts(page, cfg)
            holds = _read_holds(page, cfg)
            if holds["items_on_hold"] is not None:
                break
            page.wait_for_timeout(1000)

        return _account_result(cfg, state, checkouts=checkouts, holds=holds)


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

"""Library account browser sessions"""

import json
import os
import pathlib
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from src import vault
from src.account_config import AccountConfig, load_account_config
from src.library_capture import SETTLE_MS, USER_AGENT
from src.library_config import slugify

ROOT = pathlib.Path(__file__).resolve().parents[1]
SESSION_ROOT = ROOT / ".library-mcp" / "sessions"
DEFAULT_CDP_URL = "http://127.0.0.1:9222"


def _cdp_ready(cdp_url: str) -> bool:
    """Check whether a CDP browser is reachable"""
    try:
        with urllib.request.urlopen(f"{cdp_url}/json/version", timeout=1) as response:
            return response.status == 200
    except Exception:
        return False


def _windows_browser_exe() -> pathlib.Path | None:
    """Find Edge or Chrome executable from WSL"""
    candidates = [
        pathlib.Path("/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
        pathlib.Path("/mnt/c/Program Files/Microsoft/Edge/Application/msedge.exe"),
        pathlib.Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"),
        pathlib.Path("/mnt/c/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _windows_profile_dir(slug: str) -> str | None:
    """Windows profile path for one library account browser"""
    users_root = pathlib.Path("/mnt/c/Users")
    if not users_root.exists():
        return None
    username = os.environ.get("USER")
    user_dir = users_root / username if username else None
    if not user_dir or not user_dir.exists():
        ignored = {"Public", "Default", "Default User", "All Users"}
        choices = [path for path in users_root.iterdir() if path.is_dir() and path.name not in ignored]
        if not choices:
            return None
        user_dir = choices[0]
    profile = user_dir / "AppData" / "Local" / "library-mcp" / "profiles" / slugify(slug)
    profile.mkdir(parents=True, exist_ok=True)
    return "C:\\" + "\\".join(profile.parts[3:])


def ensure_cdp_browser(slug: str, account_url: str, cdp_url: str = DEFAULT_CDP_URL) -> bool:
    """Launch Edge or Chrome with CDP if needed"""
    if _cdp_ready(cdp_url):
        return True
    exe = _windows_browser_exe()
    profile_dir = _windows_profile_dir(slug)
    if not exe or not profile_dir:
        return False
    port = urlparse(cdp_url).port or 9222
    subprocess.Popen(
        [
            str(exe),
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile_dir}",
            account_url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        if _cdp_ready(cdp_url):
            return True
        time.sleep(0.5)
    return False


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
    if not ensure_cdp_browser(cfg.slug, cfg.account_url, cdp_url):
        raise ValueError(
            f"could not launch or connect to browser at {cdp_url}, "
            "launch Chrome or Edge with --remote-debugging-port=9222 first"
        )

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


@contextmanager
def logged_in_account(library: str):
    """Open one account page with session or vault login"""
    cfg = load_account_config(library)
    with _headless_context(cfg) as context:
        page, state = _open_logged_in_page(context, cfg)
        yield cfg, page, state

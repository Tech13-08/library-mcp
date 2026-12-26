"""Capture pages with Playwright"""

import re
from urllib.parse import quote_plus

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from src.library_config import LibraryConfig, WaitConfig

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SETTLE_MS = 2000  # availability can load after results, give stragglers time


class CaptureTimeout(TimeoutError):
    """
    Distinguishes timeouts from this file apart from other sources
    """

    pass


def build_url(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    """Build the url from the url template"""
    tool = cfg.tools[tool_name]
    url = tool.url_template
    for key, value in params.items():
        url = url.replace("{" + key + "}", quote_plus(value))
    if "{" in url:
        raise ValueError(f"unfilled placeholder in {url}")
    return url


def fetch_html(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    """Build url and fetch the html from it"""
    tool = cfg.tools[tool_name]
    url = build_url(cfg, tool_name, **params)
    return fetch_url(url, tool.wait_for)


def fetch_url(url: str, wait_for: WaitConfig | None = None) -> str:
    """Fetch html content of a url after an optional wait condition"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(user_agent=USER_AGENT)
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded")
            if wait_for:
                try:
                    if wait_for.selector:
                        page.wait_for_function(
                            """sel => {
                                const el = document.querySelector(sel);
                                return el && el.textContent.trim().length > 0;
                            }""",
                            arg=wait_for.selector,
                            timeout=wait_for.timeout_ms,
                        )
                    elif wait_for.text_pattern:
                        page.get_by_text(re.compile(wait_for.text_pattern)).first.wait_for(
                            state="attached", timeout=wait_for.timeout_ms
                        )
                except PlaywrightTimeout as e:
                    raise CaptureTimeout(f"timed out waiting at {url}: {wait_for}") from e
            page.wait_for_timeout(SETTLE_MS)
            return page.content()
        finally:
            browser.close()

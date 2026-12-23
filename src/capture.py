"""Fetch catalog pages with Playwright."""
import re
from urllib.parse import quote_plus

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from src.config import LibraryConfig
from src.executor import CaptureTimeout, LayoutChanged

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def build_url(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    tool = cfg.tools[tool_name]
    url = tool.url_pattern
    for key, value in params.items():
        url = url.replace("{" + key + "}", quote_plus(value))
    if "{" in url:
        raise LayoutChanged(f"unfilled placeholder in {url}")
    return url


def fetch_html(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    tool = cfg.tools[tool_name]
    url = build_url(cfg, tool_name, **params)
    return fetch_url(url, tool.wait_for)


def fetch_url(url: str, wait_for: dict | None = None) -> str:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent=UA)
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        if wait_for:
            try:
                if wait_for.get("selector"):
                    page.wait_for_function(
                        """sel => {
                            const el = document.querySelector(sel);
                            return el && el.textContent.trim().length > 0;
                        }""",
                        arg=wait_for["selector"],
                        timeout=wait_for.get("timeout_ms", 15000),
                    )
                elif wait_for.get("text_pattern"):
                    page.get_by_text(re.compile(wait_for["text_pattern"])).first.wait_for(
                        state="attached", timeout=wait_for.get("timeout_ms", 15000)
                    )
            except PlaywrightTimeout as e:
                browser.close()
                raise CaptureTimeout(f"timed out waiting at {url}: {wait_for}") from e
        page.wait_for_timeout(2000)
        html = page.content()
        browser.close()
        return html

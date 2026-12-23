"""Load a configured tool's page in a headless browser, return HTML."""
import re
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright

from src.config import LibraryConfig
from src.executor import LayoutChanged

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from src.executor import CaptureTimeout

def build_url(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    tool = cfg.tools[tool_name]
    url = tool.url_pattern
    for key, value in params.items():
        url = url.replace("{" + key + "}", quote_plus(value))
    if "{" in url:
        raise LayoutChanged(f"unfilled placeholder in url: {url}")
    return url


def fetch_html(cfg: LibraryConfig, tool_name: str, **params: str) -> str:
    tool = cfg.tools[tool_name]
    url = build_url(cfg, tool_name, **params)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        if tool.wait_for:
            pattern = re.compile(tool.wait_for["text_pattern"])
            try:
                page.get_by_text(pattern).first.wait_for(
                    state="attached",
                    timeout=tool.wait_for.get("timeout_ms", 10000),
                )
            except PlaywrightTimeout:
                raise CaptureTimeout(
                    f"timed out waiting for {pattern.pattern!r} at {url}"
                )
        html = page.content()
        browser.close()
    return html
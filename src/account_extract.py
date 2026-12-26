"""Library account data extraction"""

import re

from bs4 import BeautifulSoup

from src import account_prompt
from src.account_config import AccountConfig
from src.capture import SETTLE_MS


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

"""Library account data extraction"""

import re

from bs4 import BeautifulSoup

from src.account_config import AccountConfig
from src.library_capture import SETTLE_MS


def _clean_text(value: str) -> str:
    """Collapse whitespace in extracted text"""
    return " ".join(value.split())


def parse_checkouts_html(html: str, cfg: AccountConfig) -> list[dict]:
    """Parse checkout rows from account page HTML"""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(cfg.checkouts.table_selector)
    if table is None:
        return []

    rows = []
    for row_el in table.select(cfg.checkouts.row_selector):
        row = {}
        for name, field in cfg.checkouts.fields.items():
            el = row_el.select_one(field.selector)
            value = _clean_text(el.get_text(" ", strip=True)) if el else None
            pattern = field.pattern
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
    locator = page.locator(getattr(cfg.tabs, name)).first
    try:
        locator.wait_for(state="attached", timeout=5000)
    except Exception:
        page.goto(cfg.account_url, wait_until="domcontentloaded")
        page.wait_for_timeout(SETTLE_MS)
        locator = page.locator(getattr(cfg.tabs, name)).first
        locator.wait_for(state="attached", timeout=10000)
    try:
        locator.click(timeout=3000)
    except Exception:
        locator.evaluate("element => element.click()", timeout=5000)
    page.wait_for_timeout(SETTLE_MS)


def _read_checkouts(page, cfg: AccountConfig) -> list[dict]:
    """Read checkouts from an open logged-in account page"""
    _open_tab(page, cfg, "checkouts")
    return parse_checkouts_html(page.content(), cfg)


def parse_holds_html(html: str, cfg: AccountConfig) -> list[dict]:
    """Parse hold rows from account page HTML"""
    if not cfg.holds.table_selector or not cfg.holds.row_selector or not cfg.holds.fields:
        return []
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one(cfg.holds.table_selector)
    if table is None:
        return []

    rows = []
    for row_el in table.select(cfg.holds.row_selector):
        row = {}
        for name, field in cfg.holds.fields.items():
            el = row_el.select_one(field.selector)
            value = el.get_text("\n", strip=True) if el else None
            if value:
                value = "\n".join(_clean_text(line) for line in value.splitlines() if line.strip())
            if value and field.pattern:
                match = re.search(field.pattern, value, flags=re.S)
                value = _clean_text(match.group(1)) if match and match.groups() else None
            if name == "rank" and value and value.isdigit():
                value = int(value)
            row[name] = value if value not in ("", None) else None
        if cfg.holds.checkbox_selector:
            checkbox = row_el.select_one(cfg.holds.checkbox_selector)
            checkbox_value = checkbox.get("value") if checkbox else None
            row["checkbox_value"] = checkbox_value
            if checkbox_value and "|" in checkbox_value:
                row["record_id"], row["hold_id"] = checkbox_value.rsplit("|", 1)
        rows.append(row)
    return rows


def _read_holds(page, cfg: AccountConfig) -> dict:
    """Read holds summary and rows from an open logged-in account page"""
    for attempt in range(3):
        _open_tab(page, cfg, "holds")
        holds_text = page.locator(cfg.holds.panel_selector).inner_text(timeout=5000)
        summary = parse_holds_summary(
            holds_text,
            cfg.holds.items_label,
            cfg.holds.ready_label,
        )
        rows = parse_holds_html(page.content(), cfg)
        expected = summary.get("items_on_hold")
        if expected is None or len(rows) == expected or attempt == 2:
            return {**summary, "rows": rows}
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1000)

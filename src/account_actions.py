"""Library account write actions"""

import calendar
import re
from datetime import date

from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from src.account_browser import _account_result, logged_in_account
from src.account_extract import _clean_text, _open_tab, _read_holds
from src.library_capture import SETTLE_MS


def _place_hold_config(cfg):
    """Return place hold config or raise"""
    if not cfg.actions or not cfg.actions.place_hold:
        raise ValueError(f"place hold not configured for {cfg.slug}")
    return cfg.actions.place_hold


def parse_hold_candidates(html: str, result_selector: str) -> list[dict]:
    """Parse place-hold candidates from catalog search HTML"""
    soup = BeautifulSoup(html, "html.parser")
    candidates = []
    for index, cell in enumerate(soup.select(result_selector)):
        title_el = cell.select_one("a.hideIE")
        checkbox = cell.select_one("input.results_chkbox")
        links = [link.get_text(" ", strip=True) for link in cell.select("a")]
        title = _clean_text(title_el.get_text(" ", strip=True)) if title_el else None
        author = None
        for link_text in links:
            if link_text and link_text != title:
                author = _clean_text(link_text)
                break
        cell_text = _clean_text(cell.get_text(" ", strip=True))
        format_match = re.search(r"Format: ([^ ]+(?: [^ ]+)?) Available:", cell_text)
        available_match = re.search(r"Available: ([^ ]+)", cell_text)
        candidates.append(
            {
                "index": index,
                "title": title,
                "author": author,
                "format": format_match.group(1) if format_match else None,
                "available": available_match.group(1) if available_match else None,
                "record_id": checkbox.get("value") if checkbox else None,
                "text": cell_text[:180],
            }
        )
    return candidates


def _open_search(page, cfg, query: str) -> list[dict]:
    """Open catalog search and parse hold candidates"""
    action = _place_hold_config(cfg)
    url = action.search_url_template.format(query=quote_plus(query))
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(SETTLE_MS)
    return parse_hold_candidates(page.content(), action.result_selector)


def search_hold_candidates(library: str, query: str) -> dict:
    """Search catalog for place-hold candidates"""
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, candidates=[])
        return _account_result(cfg, state, candidates=_open_search(page, cfg, query))


def place_hold(
    library: str,
    query: str,
    index: int,
    pickup: str | None = None,
    expected_record_id: str | None = None,
) -> dict:
    """Place one hold and verify it appears in holds"""
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, placed=False)
        action = _place_hold_config(cfg)
        candidates = _open_search(page, cfg, query)
        if expected_record_id:
            matches = [
                item for item in candidates if item["record_id"] == expected_record_id
            ]
            if len(matches) != 1 and " by " in query.lower():
                title = query.lower().split(" by ", 1)[0]
                candidates = _open_search(page, cfg, title)
                matches = [
                    item for item in candidates if item["record_id"] == expected_record_id
                ]
            if len(matches) != 1:
                raise ValueError("candidate changed since plan, search again")
            candidate = matches[0]
            index = candidate["index"]
        else:
            if index < 0 or index >= len(candidates):
                raise ValueError(f"candidate index out of range: {index}")
            candidate = candidates[index]

        result = page.locator(action.result_selector).nth(index)
        result.locator(action.button_selector).first.click()
        selected_pickup = None
        if action.pickup_selector:
            pickup_select = page.locator(action.pickup_selector).first
            pickup_select.wait_for(state="visible", timeout=15000)
            if pickup:
                pickup_select.select_option(label=pickup)
            selected_pickup = pickup_select.evaluate(
                "el => el.options[el.selectedIndex].text"
            )
        elif pickup:
            raise ValueError(f"pickup selection not configured for {cfg.slug}")
        page.locator(action.confirm_selector).first.click()
        page.wait_for_timeout(SETTLE_MS)
        body_text = page.locator("body").inner_text(timeout=5000)
        success = action.success_text.lower() in body_text.lower()

        page.goto(cfg.account_url, wait_until="domcontentloaded")
        page.wait_for_timeout(SETTLE_MS)
        holds = _read_holds(page, cfg)
        verified = any(
            row.get("record_id") == candidate["record_id"]
            or row.get("title") == candidate["title"]
            for row in holds.get("rows", [])
        )
        return _account_result(
            cfg,
            state,
            placed=success and verified,
            success_dialog=success,
            verified=verified,
            candidate=candidate,
            pickup=selected_pickup,
            holds=holds,
        )


def _read_holds_until(page, cfg, hold_id, predicate):
    """Read holds until one row matches predicate or attempts run out"""
    after = _read_holds(page, cfg)
    for _ in range(3):
        row = _matching_hold(after.get("rows", []), hold_id=hold_id)
        if predicate(row):
            return after, row
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(SETTLE_MS)
        after = _read_holds(page, cfg)
    row = _matching_hold(after.get("rows", []), hold_id=hold_id)
    return after, row


def _matching_hold(rows, index=None, title=None, hold_id=None) -> dict:
    """Return one matching hold row or raise"""
    matches = []
    for row_index, row in enumerate(rows):
        if index is not None and row_index != index:
            continue
        if title and row.get("title", "").lower() != title.lower():
            continue
        if hold_id and row.get("hold_id") != hold_id:
            continue
        matches.append(row)
    if len(matches) != 1:
        raise ValueError(f"expected one matching hold, found {len(matches)}")
    return matches[0]


def cancel_hold(
    library: str,
    index: int | None = None,
    title: str | None = None,
    hold_id: str | None = None,
) -> dict:
    """Cancel one hold and verify it disappears"""
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, cancelled=False)
        if not cfg.holds.cancel_selector or not cfg.holds.cancel_confirm_selector:
            raise ValueError(f"cancel hold not configured for {cfg.slug}")
        holds = _read_holds(page, cfg)
        row = _matching_hold(holds.get("rows", []), index=index, title=title, hold_id=hold_id)
        checkbox_value = row.get("checkbox_value")
        if not checkbox_value:
            raise ValueError("matching hold has no checkbox value")

        _open_tab(page, cfg, "holds")
        page.locator(f'input[type="checkbox"][value="{checkbox_value}"]').check()
        page.locator(cfg.holds.cancel_selector).click()
        page.locator(cfg.holds.cancel_confirm_selector).wait_for(
            state="visible", timeout=15000
        )
        page.locator(cfg.holds.cancel_confirm_selector).click()
        page.wait_for_timeout(SETTLE_MS)
        after = _read_holds(page, cfg)
        verified = all(
            after_row.get("hold_id") != row.get("hold_id")
            for after_row in after.get("rows", [])
        )
        return _account_result(
            cfg,
            state,
            cancelled=verified,
            verified=verified,
            hold=row,
            holds=after,
        )


def edit_hold_pickup(
    library: str,
    pickup: str,
    index: int | None = None,
    title: str | None = None,
    hold_id: str | None = None,
) -> dict:
    """Change one hold pickup library and verify it"""
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, changed=False)
        if (
            not cfg.holds.edit_pickup_selector
            or not cfg.holds.pickup_selector
            or not cfg.holds.edit_pickup_confirm_selector
        ):
            raise ValueError(f"edit pickup not configured for {cfg.slug}")
        holds = _read_holds(page, cfg)
        row = _matching_hold(holds.get("rows", []), index=index, title=title, hold_id=hold_id)
        checkbox_value = row.get("checkbox_value")
        if not checkbox_value:
            raise ValueError("matching hold has no checkbox value")

        _open_tab(page, cfg, "holds")
        page.locator(f'input[type="checkbox"][value="{checkbox_value}"]').check()
        page.locator(cfg.holds.edit_pickup_selector).click()
        pickup_select = page.locator(cfg.holds.pickup_selector).first
        pickup_select.wait_for(state="visible", timeout=15000)
        pickup_select.select_option(label=pickup)
        selected_pickup = pickup_select.evaluate(
            "el => el.options[el.selectedIndex].text"
        )
        page.locator(cfg.holds.edit_pickup_confirm_selector).first.click()
        page.wait_for_timeout(SETTLE_MS)
        after, after_row = _read_holds_until(
            page, cfg, row.get("hold_id"), lambda r: r.get("pickup") == selected_pickup
        )
        verified = after_row.get("pickup") == selected_pickup
        return _account_result(
            cfg,
            state,
            changed=verified,
            verified=verified,
            hold=row,
            pickup=selected_pickup,
            holds=after,
        )


def suspend_hold(
    library: str,
    start: date,
    end: date,
    index: int | None = None,
    title: str | None = None,
    hold_id: str | None = None,
) -> dict:
    """Suspend one hold between dates and verify status"""
    if end < start:
        raise ValueError("suspend end date must be on or after start date")
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, suspended=False)
        selectors = [
            cfg.holds.suspend_selector,
            cfg.holds.suspend_start_month_selector,
            cfg.holds.suspend_start_day_selector,
            cfg.holds.suspend_start_year_selector,
            cfg.holds.suspend_end_month_selector,
            cfg.holds.suspend_end_day_selector,
            cfg.holds.suspend_end_year_selector,
            cfg.holds.suspend_confirm_selector,
        ]
        if not all(selectors):
            raise ValueError(f"suspend hold not configured for {cfg.slug}")
        holds = _read_holds(page, cfg)
        row = _matching_hold(holds.get("rows", []), index=index, title=title, hold_id=hold_id)
        checkbox_value = row.get("checkbox_value")
        if not checkbox_value:
            raise ValueError("matching hold has no checkbox value")

        _open_tab(page, cfg, "holds")
        page.locator(f'input[type="checkbox"][value="{checkbox_value}"]').check()
        page.locator(cfg.holds.suspend_selector).click()
        page.locator(cfg.holds.suspend_start_month_selector).select_option(
            label=calendar.month_name[start.month]
        )
        page.locator(cfg.holds.suspend_start_day_selector).select_option(label=str(start.day))
        page.locator(cfg.holds.suspend_start_year_selector).fill(str(start.year))
        page.locator(cfg.holds.suspend_end_month_selector).select_option(
            label=calendar.month_name[end.month]
        )
        page.locator(cfg.holds.suspend_end_day_selector).select_option(label=str(end.day))
        page.locator(cfg.holds.suspend_end_year_selector).fill(str(end.year))
        page.locator(cfg.holds.suspend_confirm_selector).click()
        page.wait_for_timeout(SETTLE_MS)
        after, after_row = _read_holds_until(
            page,
            cfg,
            row.get("hold_id"),
            lambda r: "suspend" in (r.get("status") or "").lower(),
        )
        verified = "suspend" in (after_row.get("status") or "").lower()
        return _account_result(
            cfg,
            state,
            suspended=verified,
            verified=verified,
            hold=row,
            start=start.isoformat(),
            end=end.isoformat(),
            holds=after,
        )


def unsuspend_hold(
    library: str,
    index: int | None = None,
    title: str | None = None,
    hold_id: str | None = None,
) -> dict:
    """Cancel one hold suspension and verify status"""
    with logged_in_account(library) as (cfg, page, state):
        if state["state"] != "logged_in":
            return _account_result(cfg, state, unsuspended=False)
        if not cfg.holds.unsuspend_selector:
            raise ValueError(f"unsuspend hold not configured for {cfg.slug}")
        holds = _read_holds(page, cfg)
        row = _matching_hold(holds.get("rows", []), index=index, title=title, hold_id=hold_id)
        checkbox_value = row.get("checkbox_value")
        if not checkbox_value:
            raise ValueError("matching hold has no checkbox value")

        _open_tab(page, cfg, "holds")
        page.locator(f'input[type="checkbox"][value="{checkbox_value}"]').check()
        page.locator(cfg.holds.unsuspend_selector).click()
        page.wait_for_timeout(SETTLE_MS)
        if cfg.holds.unsuspend_confirm_selector:
            confirm = page.locator(cfg.holds.unsuspend_confirm_selector)
            if confirm.count() and confirm.first.is_visible():
                confirm.first.click()
                page.wait_for_timeout(SETTLE_MS)
        after, after_row = _read_holds_until(
            page,
            cfg,
            row.get("hold_id"),
            lambda r: "suspend" not in (r.get("status") or "").lower(),
        )
        verified = "suspend" not in (after_row.get("status") or "").lower()
        return _account_result(
            cfg,
            state,
            unsuspended=verified,
            verified=verified,
            hold=row,
            holds=after,
        )

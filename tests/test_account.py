"""Tests for account config and state classification"""

import pytest

from src import account_service as account


def test_load_la_county_account_config():
    cfg = account.load_account_config("la-county")
    assert cfg.slug == "la-county-library"
    assert cfg.name == "LA County Library"
    assert cfg.system == "sirsidynix"
    assert cfg.open_selector == 'a.loginLink:has-text("My Account")'
    assert cfg.username_selector == "#j_username"
    assert cfg.password_selector == "#j_password"
    assert cfg.account_url.startswith("https://")


def test_unknown_library():
    with pytest.raises(ValueError, match="unknown library"):
        account.load_account_config("not-a-library")


def test_account_not_configured():
    with pytest.raises(ValueError, match="account not configured for cerritos-library"):
        account.load_account_config("cerritos")


def test_session_path_is_local_and_slugified():
    path = account.session_path("LA County Library")
    assert path.parts[-3:] == (".library-mcp", "sessions", "la-county-library.json")


def test_filter_storage_state_keeps_account_host_only():
    state = {
        "cookies": [
            {"name": "a", "domain": ".lacountylibrary.org"},
            {"name": "b", "domain": "catalog.lacountylibrary.org"},
            {"name": "c", "domain": ".bing.com"},
        ],
        "origins": [
            {"origin": "https://catalog.lacountylibrary.org", "localStorage": []},
            {"origin": "https://www.bing.com", "localStorage": []},
        ],
    }
    filtered = account.filter_storage_state(
        state, "https://catalog.lacountylibrary.org/client/en_US/default/search/account?"
    )
    assert [cookie["name"] for cookie in filtered["cookies"]] == ["a", "b"]
    assert [origin["origin"] for origin in filtered["origins"]] == [
        "https://catalog.lacountylibrary.org"
    ]


def test_classify_login_required_wins_over_markers():
    state = account.classify_state(True, "Checkouts Holds Fines Log Out", ["Checkouts", "Log Out"])
    assert state == {"state": "login_required", "markers": []}


def test_classify_logged_in_from_account_tabs():
    state = account.classify_state(
        False,
        "Personal Information Checkouts Holds Fines",
        ["Personal Information", "Checkouts", "Holds", "Fines", "Log Out"],
    )
    assert state["state"] == "logged_in"
    assert state["markers"] == ["Personal Information", "Checkouts", "Holds", "Fines"]


def test_classify_unknown_without_enough_markers():
    state = account.classify_state(False, "Catalog search", ["Checkouts", "Holds"])
    assert state == {"state": "unknown", "markers": []}


def test_parse_checkouts_html():
    cfg = account.load_account_config("la-county")
    html = """
    <table id="myCheckouts_checkoutslistnonmobile_table">
      <tr><th>Title / Author</th><th>Times Renewed</th><th>Date Due</th></tr>
      <tr class="checkoutsLine">
        <td class="checkoutsAlert"></td>
        <td class="checkoutsCoverArt"></td>
        <td class="checkoutsBookInfo">
          <a class="hideIE" href="#">Firefight</a>
          <div class="checkouts_author">Sanderson, Brandon</div>
          <span class="fieldValue checkouts_callNumber">Fiction in Young Adult</span>
        </td>
        <td class="checkoutsRenewCount">0</td>
        <td class="checkoutsDueDate">1/5/27</td>
      </tr>
    </table>
    """
    assert account.parse_checkouts_html(html, cfg) == [
        {
            "title": "Firefight",
            "author": "Sanderson, Brandon",
            "call_number": "Fiction in Young Adult",
            "renew_count": 0,
            "due_date": "1/5/27",
        }
    ]


def test_parse_holds_summary():
    text = "Digital Holds\\nLibrary Holds\\nItems on Hold: 0\\nReady for Pickup: 0"
    assert account.parse_holds_summary(text) == {
        "items_on_hold": 0,
        "ready_for_pickup": 0,
    }


def _valid_account_raw():
    return {
        "account_url": "https://example.com/account",
        "login": {
            "open_selector": None,
            "username_selector": "#username",
            "password_selector": "#password",
            "submit_selector": "#submit",
        },
        "logged_in_texts": ["Checkouts", "Log Out"],
        "tabs": {"checkouts": "#checkoutsTab", "holds": "#holdsTab"},
        "checkouts": {
            "table_selector": "table",
            "row_selector": "tr",
            "fields": {
                "title": {"selector": ".title"},
                "due_date": {"selector": ".due"},
            },
        },
        "holds": {"panel_selector": "#holds"},
    }


def test_account_config_rejects_bad_nested_yaml():
    from types import SimpleNamespace

    import pytest

    public = SimpleNamespace(slug="example", name="Example", system="test")
    raw = _valid_account_raw()
    raw["tabs"] = {"checkouts": "#checkoutsTab"}
    with pytest.raises(ValueError, match="tabs.holds"):
        account.account_config_from_raw(public, raw)

    raw = _valid_account_raw()
    raw["checkouts"]["fields"] = {"title": {"selector": ".title"}}
    with pytest.raises(ValueError, match="missing due_date"):
        account.account_config_from_raw(public, raw)

    raw = _valid_account_raw()
    raw["logged_in_texts"] = ["Checkouts", ""]
    with pytest.raises(ValueError, match="logged_in_texts"):
        account.account_config_from_raw(public, raw)


def test_parse_holds_html():
    cfg = account.load_account_config("la-county")
    html = """
    <table id="myHolds_holdslistnonmobile_table" class="holdsList sortable">
      <tr class="holdsHeader"><td>Title/Author</td></tr>
      <tr class="pickupHoldsLine">
        <td class="holdsAlert"></td>
        <td class="holdsCoverArt"></td>
        <td class="holdsID">
          <a id="detailClick_0" class="hideIE" href="#">Dune</a>
          <br><br>Herbert, Frank,<br>Shelf Number: FIC HERBERT
        </td>
        <td class="holdsStatus">Pending</td>
        <td class="holdsPickup">Artesia Library</td>
        <td class="holdsDate">12/25/27</td>
        <td class="holdsRank">1</td>
        <td><input class="listItem holdsCheckbox" type="checkbox"
             value="ent://SD_ILS/0/SD_ILS:1792216|39557646"></td>
      </tr>
    </table>
    """
    rows = account.parse_holds_html(html, cfg)
    assert rows == [
        {
            "title": "Dune",
            "author": "Herbert, Frank,",
            "call_number": "FIC HERBERT",
            "status": "Pending",
            "pickup": "Artesia Library",
            "expires": "12/25/27",
            "rank": 1,
            "checkbox_value": "ent://SD_ILS/0/SD_ILS:1792216|39557646",
            "record_id": "ent://SD_ILS/0/SD_ILS:1792216",
            "hold_id": "39557646",
        }
    ]


def test_parse_hold_candidates():
    from src.account_actions import parse_hold_candidates

    html = """
    <div class="results_cell">
      <input class="results_chkbox" type="checkbox" value="ent://SD_ILS/0/SD_ILS:1792216">
      <a class="hideIE" href="#">Dune</a>
      <a href="#">Herbert, Frank,</a>
      <input type="button" value="Place Hold">
    </div>
    """
    candidates = parse_hold_candidates(html, "div.results_cell")
    assert candidates[0]["index"] == 0
    assert candidates[0]["title"] == "Dune"
    assert candidates[0]["author"] == "Herbert, Frank,"
    assert candidates[0]["record_id"] == "ent://SD_ILS/0/SD_ILS:1792216"

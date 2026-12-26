"""Library account config loading"""

import pathlib
from dataclasses import dataclass

import yaml

from src.library_config import FieldConfig, load_config, resolve_library

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACCOUNT_CONFIGS_DIR = ROOT / "account_configs"
ACCOUNT_TEMPLATES_DIR = ROOT / "account_templates"


@dataclass
class TabsConfig:
    """
    checkouts: checkouts tab selector
    holds: holds tab selector
    """

    checkouts: str
    holds: str


@dataclass
class CheckoutsConfig:
    """
    table_selector: checkouts table selector
    row_selector: one checkout row selector inside table
    fields: checkout fields by output name
    checkbox_selector: checkout selection checkbox selector inside row
    renew_selector: renew selected checkouts button selector
    """

    table_selector: str
    row_selector: str
    fields: dict[str, FieldConfig]
    checkbox_selector: str | None = None
    renew_selector: str | None = None


@dataclass
class HoldsConfig:
    """
    panel_selector: holds panel selector
    items_label: total holds count label
    ready_label: ready holds count label
    table_selector: holds table selector
    row_selector: one hold row selector inside table
    fields: hold fields by output name
    checkbox_selector: hold selection checkbox selector inside row
    cancel_selector: cancel selected holds button selector
    cancel_confirm_selector: confirm cancel holds button selector
    edit_pickup_selector: edit pickup location button selector
    pickup_selector: pickup library select selector
    edit_pickup_confirm_selector: confirm edit pickup button selector
    suspend_selector: suspend selected holds button selector
    unsuspend_selector: cancel hold suspension button selector
    unsuspend_confirm_selector: confirm cancel hold suspension button selector
    suspend_start_month_selector: suspend hold control selector
    suspend_confirm_selector: suspend hold control selector
    suspend_end_year_selector: suspend hold control selector
    suspend_end_day_selector: suspend hold control selector
    suspend_end_month_selector: suspend hold control selector
    suspend_start_year_selector: suspend hold control selector
    suspend_start_day_selector: suspend hold control selector
    """

    panel_selector: str
    items_label: str = "Items on Hold"
    ready_label: str = "Ready for Pickup"
    table_selector: str | None = None
    row_selector: str | None = None
    fields: dict[str, FieldConfig] | None = None
    checkbox_selector: str | None = None
    cancel_selector: str | None = None
    cancel_confirm_selector: str | None = None
    edit_pickup_selector: str | None = None
    pickup_selector: str | None = None
    edit_pickup_confirm_selector: str | None = None
    suspend_selector: str | None = None
    unsuspend_selector: str | None = None
    unsuspend_confirm_selector: str | None = None
    suspend_start_month_selector: str | None = None
    suspend_confirm_selector: str | None = None
    suspend_end_year_selector: str | None = None
    suspend_end_day_selector: str | None = None
    suspend_end_month_selector: str | None = None
    suspend_start_year_selector: str | None = None
    suspend_start_day_selector: str | None = None


@dataclass
class PlaceHoldConfig:
    """
    search_url_template: catalog search URL with {query}
    result_selector: one search result selector
    button_selector: place hold button selector inside result
    pickup_selector: pickup library select selector, optional for single-branch libraries
    confirm_selector: confirm place hold button selector
    success_text: success marker text
    """

    search_url_template: str
    result_selector: str
    button_selector: str
    confirm_selector: str
    success_text: str
    pickup_selector: str | None = None


@dataclass
class ActionsConfig:
    """
    place_hold: place hold action config
    """

    place_hold: PlaceHoldConfig | None = None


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
    tabs: TabsConfig
    checkouts: CheckoutsConfig
    holds: HoldsConfig
    actions: ActionsConfig | None = None


def _mapping(value, name: str) -> dict:
    """Require a YAML mapping"""
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping")
    return value


def _string(value, name: str) -> str:
    """Require a non-empty YAML string"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _optional_string(value, name: str) -> str | None:
    """Require a YAML string or null"""
    if value is None:
        return None
    return _string(value, name)


def _reject_unknown(raw: dict, allowed: set[str], name: str) -> None:
    """Reject unknown YAML keys"""
    unknown = set(raw) - allowed
    if unknown:
        raise ValueError(f"unknown {name} config keys: {sorted(unknown)}")


def _tabs_from_raw(raw) -> TabsConfig:
    """Build tabs config from parsed YAML"""
    raw = _mapping(raw, "tabs")
    _reject_unknown(raw, {"checkouts", "holds"}, "tabs")
    return TabsConfig(
        checkouts=_string(raw.get("checkouts"), "tabs.checkouts"),
        holds=_string(raw.get("holds"), "tabs.holds"),
    )


def _checkouts_from_raw(raw) -> CheckoutsConfig:
    """Build checkouts config from parsed YAML"""
    raw = _mapping(raw, "checkouts")
    _reject_unknown(
        raw,
        {"table_selector", "row_selector", "fields", "checkbox_selector", "renew_selector"},
        "checkouts",
    )
    fields_raw = _mapping(raw.get("fields"), "checkouts.fields")
    if not fields_raw:
        raise ValueError("checkouts.fields must not be empty")

    fields = {}
    for name, field_raw in fields_raw.items():
        field_raw = _mapping(field_raw, f"checkouts.fields.{name}")
        _reject_unknown(field_raw, {"selector", "pattern"}, f"checkouts.fields.{name}")
        fields[name] = FieldConfig(
            selector=_string(field_raw.get("selector"), f"checkouts.fields.{name}.selector"),
            pattern=_optional_string(
                field_raw.get("pattern"), f"checkouts.fields.{name}.pattern"
            ),
        )
    for required in ("title", "due_date"):
        if required not in fields:
            raise ValueError(f"checkouts.fields missing {required}")

    return CheckoutsConfig(
        table_selector=_string(raw.get("table_selector"), "checkouts.table_selector"),
        row_selector=_string(raw.get("row_selector"), "checkouts.row_selector"),
        fields=fields,
        checkbox_selector=_optional_string(raw.get("checkbox_selector"), "checkouts.checkbox_selector"),
        renew_selector=_optional_string(raw.get("renew_selector"), "checkouts.renew_selector"),
    )


def _fields_from_raw(raw, name: str) -> dict[str, FieldConfig]:
    """Build field configs from parsed YAML"""
    raw = _mapping(raw, name)
    if not raw:
        raise ValueError(f"{name} must not be empty")
    fields = {}
    for field_name, field_raw in raw.items():
        field_raw = _mapping(field_raw, f"{name}.{field_name}")
        _reject_unknown(field_raw, {"selector", "pattern"}, f"{name}.{field_name}")
        fields[field_name] = FieldConfig(
            selector=_string(field_raw.get("selector"), f"{name}.{field_name}.selector"),
            pattern=_optional_string(field_raw.get("pattern"), f"{name}.{field_name}.pattern"),
        )
    return fields


def _holds_from_raw(raw) -> HoldsConfig:
    """Build holds config from parsed YAML"""
    raw = _mapping(raw, "holds")
    _reject_unknown(
        raw,
        {
            "panel_selector",
            "items_label",
            "ready_label",
            "table_selector",
            "row_selector",
            "fields",
            "checkbox_selector",
            "cancel_selector",
            "cancel_confirm_selector",
            "edit_pickup_selector",
            "pickup_selector",
            "edit_pickup_confirm_selector",
            "suspend_selector",
            "unsuspend_selector",
            "unsuspend_confirm_selector",
            "suspend_start_month_selector",
            "suspend_confirm_selector",
            "suspend_end_year_selector",
            "suspend_end_day_selector",
            "suspend_end_month_selector",
            "suspend_start_year_selector",
            "suspend_start_day_selector",
        },
        "holds",
    )
    return HoldsConfig(
        panel_selector=_string(raw.get("panel_selector"), "holds.panel_selector"),
        items_label=_string(raw.get("items_label", "Items on Hold"), "holds.items_label"),
        ready_label=_string(raw.get("ready_label", "Ready for Pickup"), "holds.ready_label"),
        table_selector=_optional_string(raw.get("table_selector"), "holds.table_selector"),
        row_selector=_optional_string(raw.get("row_selector"), "holds.row_selector"),
        fields=_fields_from_raw(raw["fields"], "holds.fields") if "fields" in raw else None,
        checkbox_selector=_optional_string(raw.get("checkbox_selector"), "holds.checkbox_selector"),
        cancel_selector=_optional_string(raw.get("cancel_selector"), "holds.cancel_selector"),
        cancel_confirm_selector=_optional_string(
            raw.get("cancel_confirm_selector"), "holds.cancel_confirm_selector"
        ),
        edit_pickup_selector=_optional_string(
            raw.get("edit_pickup_selector"), "holds.edit_pickup_selector"
        ),
        pickup_selector=_optional_string(raw.get("pickup_selector"), "holds.pickup_selector"),
        edit_pickup_confirm_selector=_optional_string(
            raw.get("edit_pickup_confirm_selector"), "holds.edit_pickup_confirm_selector"
        ),
        suspend_selector=_optional_string(raw.get("suspend_selector"), "holds.suspend_selector"),
        unsuspend_selector=_optional_string(
            raw.get("unsuspend_selector"), "holds.unsuspend_selector"
        ),
        unsuspend_confirm_selector=_optional_string(
            raw.get("unsuspend_confirm_selector"), "holds.unsuspend_confirm_selector"
        ),
        suspend_start_month_selector=_optional_string(raw.get("suspend_start_month_selector"), "holds.suspend_start_month_selector"),
        suspend_confirm_selector=_optional_string(raw.get("suspend_confirm_selector"), "holds.suspend_confirm_selector"),
        suspend_end_year_selector=_optional_string(raw.get("suspend_end_year_selector"), "holds.suspend_end_year_selector"),
        suspend_end_day_selector=_optional_string(raw.get("suspend_end_day_selector"), "holds.suspend_end_day_selector"),
        suspend_end_month_selector=_optional_string(raw.get("suspend_end_month_selector"), "holds.suspend_end_month_selector"),
        suspend_start_year_selector=_optional_string(raw.get("suspend_start_year_selector"), "holds.suspend_start_year_selector"),
        suspend_start_day_selector=_optional_string(raw.get("suspend_start_day_selector"), "holds.suspend_start_day_selector"),
    )


def _actions_from_raw(raw) -> ActionsConfig | None:
    """Build actions config from parsed YAML"""
    if raw is None:
        return None
    raw = _mapping(raw, "actions")
    _reject_unknown(raw, {"place_hold"}, "actions")
    if "place_hold" not in raw:
        return ActionsConfig()
    place_hold = _mapping(raw["place_hold"], "actions.place_hold")
    _reject_unknown(
        place_hold,
        {
            "search_url_template",
            "result_selector",
            "button_selector",
            "pickup_selector",
            "confirm_selector",
            "success_text",
        },
        "actions.place_hold",
    )
    return ActionsConfig(
        place_hold=PlaceHoldConfig(
            search_url_template=_string(
                place_hold.get("search_url_template"), "actions.place_hold.search_url_template"
            ),
            result_selector=_string(
                place_hold.get("result_selector"), "actions.place_hold.result_selector"
            ),
            button_selector=_string(
                place_hold.get("button_selector"), "actions.place_hold.button_selector"
            ),
            pickup_selector=_optional_string(
                place_hold.get("pickup_selector"), "actions.place_hold.pickup_selector"
            ),
            confirm_selector=_string(
                place_hold.get("confirm_selector"), "actions.place_hold.confirm_selector"
            ),
            success_text=_string(place_hold.get("success_text"), "actions.place_hold.success_text"),
        )
    )


def load_account_config(library: str) -> AccountConfig:
    """Load account config linked to a public library config by slug"""
    public = load_config(str(resolve_library(library)))
    path = ACCOUNT_CONFIGS_DIR / f"{public.slug}.yaml"
    if not path.exists():
        raise ValueError(f"account not configured for {public.slug}")

    return account_config_from_raw(public, yaml.safe_load(path.read_text()) or {})


def account_config_from_raw(public, raw: dict) -> AccountConfig:
    """Build account config from parsed YAML"""
    raw = _mapping(raw, "account")
    _reject_unknown(
        raw,
        {"account_url", "login", "logged_in_texts", "tabs", "checkouts", "holds", "actions"},
        "account",
    )

    login = _mapping(raw.get("login"), "login")
    _reject_unknown(
        login,
        {"open_selector", "username_selector", "password_selector", "submit_selector"},
        "login",
    )

    account_url = _string(raw.get("account_url"), "account_url")
    if not account_url.startswith("https://"):
        raise ValueError("account_url must use https")

    logged_in_texts = raw.get("logged_in_texts")
    if not isinstance(logged_in_texts, list) or not logged_in_texts:
        raise ValueError("logged_in_texts must be a non-empty list")
    logged_in_texts = [
        _string(text, f"logged_in_texts[{i}]") for i, text in enumerate(logged_in_texts)
    ]

    return AccountConfig(
        slug=public.slug,
        name=public.name,
        system=public.system or "unknown",
        account_url=account_url,
        open_selector=_optional_string(login.get("open_selector"), "login.open_selector"),
        username_selector=_string(login.get("username_selector"), "login.username_selector"),
        password_selector=_string(login.get("password_selector"), "login.password_selector"),
        submit_selector=_string(login.get("submit_selector"), "login.submit_selector"),
        logged_in_texts=logged_in_texts,
        tabs=_tabs_from_raw(raw.get("tabs")),
        checkouts=_checkouts_from_raw(raw.get("checkouts")),
        holds=_holds_from_raw(raw.get("holds")),
        actions=_actions_from_raw(raw.get("actions")),
    )


def render_account_template(
    system: str,
    account_url: str,
    search_url_template: str,
) -> dict:
    """Render account config dict from a system template"""
    template = ACCOUNT_TEMPLATES_DIR / f"{system}.yaml"
    if not template.exists():
        raise ValueError(f"account template not found for {system}")
    text = template.read_text()
    text = text.replace("{account_url}", account_url)
    text = text.replace("{search_url_template}", search_url_template)
    return yaml.safe_load(text)

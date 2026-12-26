"""Library account config loading"""

import pathlib
from dataclasses import dataclass

import yaml

from src.config import load_config, resolve_library

ROOT = pathlib.Path(__file__).resolve().parents[1]
ACCOUNT_CONFIGS_DIR = ROOT / "account_configs"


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

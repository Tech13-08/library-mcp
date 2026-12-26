"""Validate config against live catalog"""

import re

from src.library_capture import fetch_html
from src.library_config import load_config
from src.library_tool_runner import run_tool

MIN_AVAILABILITY_COVERAGE = 0.7
MIN_SANE_FRACTION = 0.7
MAX_AVAILABILITY_LENGTH = 60
AVAILABILITY_PREFIXES = (
    "available",
    "check shelf",
    "on shelf",
    "checked out",
    "due",
    "on order",
    "in transit",
    "in use",
    "lost",
    "missing",
    "all copies",
    "some copies",
    "copies available",
    "not available",
    "unavailable",
    "on hold",
    "being held",
    "in processing",
    "recently returned",
    "just returned",
    "shelving",
    "damaged",
    "withdrawn",
    "library use only",
    "reference",
)


class ValidationError(ValueError):
    """
    Distinguishes value errors from this file apart from other sources
    """

    pass


def _looks_like_availability(value: str) -> bool:
    """Check if value looks like an availability status/quantity"""
    text = " ".join(value.split())
    lower = text.lower()
    if not text or len(text) > MAX_AVAILABILITY_LENGTH:
        return False
    if lower == "unlimited" or text.isdigit():
        return True
    if re.fullmatch(r"\d+\s+(of\s+\d+\s+)?(copies?\s+)?available", lower):
        return True
    if re.fullmatch(r"\d+\s+copies?", lower):
        return True
    return lower.startswith(AVAILABILITY_PREFIXES)


def validate_config(path: str, test_queries=("Steelheart", "Dune")) -> dict:
    """Run config on live test queries"""
    cfg = load_config(path)
    results = {}
    for q in test_queries:
        html = fetch_html(cfg, "search_catalog", query=q)
        results[q] = run_tool(cfg, "search_catalog", html)
    cov = coverage(results)
    if cov.get("availability", 0) < MIN_AVAILABILITY_COVERAGE:
        raise ValidationError(f"availability coverage too low: {cov}")
    values = [r["availability"] for rows in results.values() for r in rows if r.get("availability")]
    sane = sum(1 for v in values if _looks_like_availability(v))
    if values and sane / len(values) < MIN_SANE_FRACTION:
        raise ValidationError(f"availability values look wrong: {values[:3]}")
    return results


def coverage(results: dict) -> dict:
    """Fraction of rows with value present, per field"""
    rows = [r for rows_ in results.values() for r in rows_]
    if not rows:
        return {}
    return {f: round(sum(1 for r in rows if r.get(f)) / len(rows), 2) for f in rows[0]}

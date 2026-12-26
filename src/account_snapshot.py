"""Prompt building for unknown library account systems"""

import re

from bs4 import BeautifulSoup, NavigableString

KEEP_TEXT = [
    "account",
    "checkouts",
    "holds",
    "fines",
    "personal information",
    "log in",
    "log out",
    "title",
    "author",
    "due",
    "renew",
    "call number",
    "items on hold",
    "ready for pickup",
    "pickup",
    "status",
    "queue",
    "expires",
    "cancel",
    "place hold",
    "library card",
    "pin",
    "password",
    "username",
]

def _clean(value: str) -> str:
    """Collapse whitespace"""
    return " ".join(value.split())


def _keep_text(value: str) -> str | None:
    """Keep generic account labels, redact personal text"""
    text = _clean(value)
    if not text:
        return None
    if len(text) > 50:
        return "[text]"

    base = re.sub(r":\s*\d+$", "", text).strip()
    base = re.sub(r"\(\d+\)$", "", base).strip(" :")
    lowered = base.lower()
    if re.search(r"\d", base):
        return "[text]"
    if lowered in KEEP_TEXT:
        return base

    parts = [part.strip() for part in re.split(r"\s*(?:/|\||-)\s*", lowered) if part.strip()]
    if parts and all(part in KEEP_TEXT for part in parts):
        return base

    generic_words = {word for phrase in KEEP_TEXT for word in phrase.split()}
    generic_words.update({"date", "enter", "my", "number", "search", "submit"})
    words = re.findall(r"[a-z]+", lowered)
    if words and all(word in generic_words for word in words):
        return base
    return "[text]"


def _attrs(el) -> str:
    """Render safe identifying attributes"""
    parts = []
    if el.get("id"):
        parts.append(f"#{el['id']}")
    classes = [cls for cls in el.get("class", []) if len(cls) <= 40]
    if classes:
        parts.append("." + ".".join(classes[:4]))
    for attr in ["type", "role", "name", "aria-label", "placeholder"]:
        if el.get(attr):
            value = _keep_text(str(el[attr])) or "[text]"
            parts.append(f'[{attr}="{value}"]')
    href = el.get("href")
    if href and href.startswith("#"):
        parts.append(f'[href="{href}"]')
    return "".join(parts)


def _hidden(el) -> bool:
    """Check obvious hidden markers"""
    classes = set(el.get("class", []))
    style = (el.get("style") or "").replace(" ", "").lower()
    return (
        "hidden" in classes
        or "display:none" in style
        or el.has_attr("hidden")
        or el.get("aria-hidden") == "true"
        or el.get("type") == "hidden"
    )


def snapshot_tree(html: str, max_lines: int = 220) -> str:
    """Render a redacted account DOM snapshot for selector prompting"""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "svg", "iframe", "noscript", "head"]):
        tag.decompose()

    lines: list[str] = []

    def signature(el) -> tuple:
        direct_text = " ".join(
            str(child) for child in el.children if isinstance(child, NavigableString)
        )
        href = el.get("href") or ""
        return (
            el.name,
            el.get("id"),
            tuple(sorted(el.get("class", []))),
            href if href.startswith("#") else None,
            _keep_text(direct_text),
        )

    def walk(el, depth: int = 0) -> None:
        if len(lines) >= max_lines or _hidden(el):
            return
        direct_text = " ".join(
            str(child) for child in el.children if isinstance(child, NavigableString)
        )
        kept = _keep_text(direct_text)
        label = f"{'  ' * depth}{el.name}{_attrs(el)}"
        if kept:
            label += f' "{kept}"'
        lines.append(label)

        children = [child for child in el.children if getattr(child, "name", None)]
        seen: dict[tuple, int] = {}
        for child in children:
            sig = signature(child)
            seen[sig] = seen.get(sig, 0) + 1
            if seen[sig] > 2:
                if seen[sig] == 3:
                    lines.append(f"{'  ' * (depth + 1)}... repeated {child.name} omitted")
                continue
            walk(child, depth + 1)

    body = soup.body or soup
    for child in body.children:
        if getattr(child, "name", None):
            walk(child)
    return "\n".join(lines[:max_lines])



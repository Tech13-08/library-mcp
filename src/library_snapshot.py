"""Prune full HTML into a compact DOM tree for compile prompts"""

from bs4 import BeautifulSoup, Tag

DROP = {
    "script",
    "style",
    "svg",
    "iframe",
    "noscript",
    "head",
    "nav",
    "header",
    "footer",
}
MAX_TEXT = 60
MAX_LINES = 200
MAX_CLASS_LEN = 30
MIN_REPEATED_CHILDREN = 3
MIN_REGION_TEXT = 800

AVAILABILITY_KEYWORDS = ("available", "checked out", "on shelf", "copies")


def _hidden(el: Tag) -> bool:
    """Check if element is hidden"""
    style = (el.get("style") or "").replace(" ", "")
    return "display:none" in style or el.get("aria-hidden") == "true" or el.has_attr("hidden")


def _classes(el: Tag) -> list[str]:
    """Find up to 3 stable class names"""
    out = []
    for c in el.get("class") or []:
        if len(c) <= MAX_CLASS_LEN and not any(ch.isdigit() for ch in c):
            out.append(c)
    return out[:3]


def _signature(el: Tag) -> tuple:
    """Pairing for detecting repeated siblings"""
    return (el.name, tuple(_classes(el)))


def _label(el: Tag) -> str:
    """Tag, stable classes, and direct text as one snapshot label"""
    classes = ".".join(_classes(el))
    label = el.name + (f".{classes}" if classes else "")
    direct = " ".join(t.strip() for t in el.find_all(string=True, recursive=False) if t.strip())
    if direct:
        label += f' "{direct[:MAX_TEXT]}"'
    return label


def _keep_count(child: Tag, depth: int) -> int:
    """How many repeated siblings to keep as examples"""
    keep = 2 if depth <= 2 or child.name in ("tr", "li") else 1
    text = child.get_text(" ", strip=True).lower()
    if any(k in text for k in AVAILABILITY_KEYWORDS):
        keep = max(keep, 3)
    return keep


def _render(el: Tag, depth: int, lines: list[str]) -> None:
    """Append kept elements as indented lines, pruning the rest"""
    if len(lines) >= MAX_LINES or el.name in DROP or _hidden(el):
        return
    if not el.get_text(" ", strip=True):
        return
    lines.append("  " * depth + _label(el))
    seen: dict[tuple, int] = {}
    for child in el.find_all(recursive=False):
        if not isinstance(child, Tag):
            continue
        sig = _signature(child)
        seen[sig] = seen.get(sig, 0) + 1
        keep = _keep_count(child, depth)
        if seen[sig] > keep:
            if seen[sig] == keep + 1:
                lines.append("  " * (depth + 1) + f"... repeated {child.name} siblings")
            continue
        _render(child, depth + 1, lines)


def _result_region(soup: BeautifulSoup, query: str) -> Tag:
    """Find smallest element that looks like the results container"""
    body = soup.body or soup
    best = body
    for el in body.find_all(True):
        if el.name in DROP or _hidden(el):
            continue
        children = [c for c in el.find_all(recursive=False) if isinstance(c, Tag)]
        sigs = [c.name for c in children]
        most = max((sigs.count(s) for s in set(sigs)), default=0)
        text = el.get_text(" ", strip=True)
        if (
            most >= MIN_REPEATED_CHILDREN
            and len(text) > MIN_REGION_TEXT
            and query.lower() in text.lower()
        ):
            if len(text) < len(best.get_text(" ", strip=True)):
                best = el
    return best


def snapshot_tree(html: str, query: str) -> str:
    """Prune page HTML into compact DOM tree around search results"""
    soup = BeautifulSoup(html, "html.parser")
    region = _result_region(soup, query)
    lines: list[str] = []
    _render(region, 0, lines)
    return "\n".join(lines)

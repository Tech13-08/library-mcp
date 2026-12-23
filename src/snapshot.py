"""Prune full HTML into a compact DOM tree for compile prompts."""
from bs4 import BeautifulSoup, Tag

DROP = {"script", "style", "svg", "iframe", "noscript", "head", "nav", "header", "footer"}
MAX_TEXT = 60
MAX_LINES = 200


def _hidden(el: Tag) -> bool:
    style = (el.get("style") or "").replace(" ", "")
    return "display:none" in style or el.get("aria-hidden") == "true" or el.has_attr("hidden")


def _classes(el: Tag) -> list[str]:
    out = []
    for c in el.get("class") or []:
        if len(c) <= 30 and not any(ch.isdigit() for ch in c):
            out.append(c)
    return out[:3]


def _signature(el: Tag) -> tuple:
    return (el.name, tuple(_classes(el)))


def _render(el: Tag, depth: int, lines: list[str]) -> None:
    if len(lines) >= MAX_LINES or el.name in DROP or _hidden(el):
        return
    if not el.get_text(" ", strip=True):
        return
    classes = ".".join(_classes(el))
    label = el.name + (f".{classes}" if classes else "")
    direct = " ".join(t.strip() for t in el.find_all(string=True, recursive=False) if t.strip())
    if direct:
        label += f' "{direct[:MAX_TEXT]}"'
    lines.append("  " * depth + label)
    children = [c for c in el.find_all(recursive=False) if isinstance(c, Tag)]
    seen: dict[tuple, int] = {}
    for child in children:
        sig = _signature(child)
        seen[sig] = seen.get(sig, 0) + 1
        keep = 2 if depth <= 2 or child.name in ("tr", "li") else 1
        text = child.get_text(" ", strip=True).lower()
        if any(k in text for k in ("available", "checked out", "on shelf", "copies")):
            keep = max(keep, 3)
        if seen[sig] > keep:
            if seen[sig] == keep + 1:
                lines.append("  " * (depth + 1) + f"... repeated {child.name} siblings")
            continue
        _render(child, depth + 1, lines)


def snapshot_tree(html: str, query: str = "Steelheart") -> str:
    soup = BeautifulSoup(html, "html.parser")
    region = _result_region(soup, query)
    lines: list[str] = []
    _render(region, 0, lines)
    return "\n".join(lines)


def _result_region(soup: BeautifulSoup, query: str) -> Tag:
    body = soup.body or soup
    best = body
    for el in body.find_all(True):
        if el.name in DROP or _hidden(el):
            continue
        children = [c for c in el.find_all(recursive=False) if isinstance(c, Tag)]
        sigs = [c.name for c in children]
        most = max((sigs.count(s) for s in set(sigs)), default=0)
        text = el.get_text(" ", strip=True)
        if most >= 3 and len(text) > 800 and query.lower() in text.lower():
            if len(text) < len(best.get_text(" ", strip=True)):
                best = el
    return best

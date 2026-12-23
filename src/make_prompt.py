"""Generate a snapshot compile prompt from a search results URL."""
import argparse
import pathlib

from src.capture import fetch_url
from src.prompt import build_snapshot_prompt
from src.snapshot import snapshot_tree


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("search_url")
    parser.add_argument("--query", default="Steelheart")
    parser.add_argument("--out", default="/tmp/snapshot-prompt.txt")
    args = parser.parse_args()

    html = fetch_url(args.search_url)
    tree = snapshot_tree(html, args.query)
    if len(tree) < 300 or "403" in tree[:200] or "Forbidden" in tree[:200]:
        raise SystemExit(f"capture looks blocked or empty:\n{tree[:300]}")
    prompt = build_snapshot_prompt(args.name, args.search_url, html, args.query)
    pathlib.Path(args.out).write_text(prompt)
    print(f"wrote {args.out} ({len(prompt)} chars)")


if __name__ == "__main__":
    main()

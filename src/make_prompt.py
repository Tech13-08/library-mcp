"""Generate a snapshot compile prompt from a search results URL."""
import argparse
import pathlib

from playwright.sync_api import sync_playwright

from src.prompt import build_snapshot_prompt
from src.prompt import page_leaf_texts

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("search_url")
    parser.add_argument("--example", default="configs/la-county-library.yaml")
    parser.add_argument("--out", default="/tmp/snapshot-prompt.txt")
    args = parser.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        )
        page = context.new_page()
        page.goto(args.search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        html = page.content()
        leaves = page_leaf_texts(html)
        if len(leaves) < 20 or any("403" in t or "Forbidden" in t for t in leaves[:5]):
            raise SystemExit(f"capture looks blocked or empty: {leaves[:5]}")
        browser.close()

    prompt = build_snapshot_prompt(args.name, args.search_url, html, args.example)
    pathlib.Path(args.out).write_text(prompt)
    print(f"wrote {args.out} ({len(prompt)} chars)")


if __name__ == "__main__":
    main()
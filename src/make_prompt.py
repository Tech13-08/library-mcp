"""Generate a snapshot compile prompt from a search results URL."""
import argparse
import pathlib

from playwright.sync_api import sync_playwright

from src.prompt import build_snapshot_prompt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("search_url")
    parser.add_argument("--example", default="configs/la-county-library.yaml")
    parser.add_argument("--out", default="/tmp/snapshot-prompt.txt")
    args = parser.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(args.search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        html = page.content()
        browser.close()

    prompt = build_snapshot_prompt(args.name, args.search_url, html, args.example)
    pathlib.Path(args.out).write_text(prompt)
    print(f"wrote {args.out} ({len(prompt)} chars)")


if __name__ == "__main__":
    main()
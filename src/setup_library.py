import argparse
import pathlib
import time

import yaml

from src.capture import fetch_url
from src.detect import detect_system
from src.prompt import coverage, validate_config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("search_url")
    args = parser.parse_args()
    start = time.time()

    html = fetch_url(args.search_url)
    system = detect_system(html)
    print(f"detected: {system}")
    if system is None:
        print("unknown system, use make_prompt compile flow")
        return

    template = yaml.safe_load(pathlib.Path(f"templates/{system}.yaml").read_text())
    slug = args.name.lower().replace(" ", "-")
    url_pattern = args.search_url.replace("Steelheart", "{query}")
    cfg = {
        "site": slug,
        "name": args.name,
        "version": 2,
        "system": system,
        "tools": {
            name: {"url_pattern": url_pattern, **tool}
            for name, tool in template["tools"].items()
        },
    }
    path = pathlib.Path(f"configs/{slug}.yaml")
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    results = validate_config(str(path))
    print(results["Steelheart"][:2])
    print(coverage(results))
    print(f"model calls: 0, elapsed: {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check Chromium Stable Linux releases and update pinned upstream files."""

import argparse
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROMIUM_DASH_URL = "https://chromiumdash.appspot.com/fetch_releases?channel=Stable&platform=Linux&num=5"
UG_BASE = "https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium"


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "spaceship-updater/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_version(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def latest_stable_linux() -> str:
    data = json.loads(fetch_text(CHROMIUM_DASH_URL))
    if not data:
        raise RuntimeError("Empty Chromium Dash response")
    return str(data[0]["version"]).strip()


def refresh_ungoogled_lists(tag: str) -> bool:
    cfg_dir = ROOT / "config" / "ungoogled"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    for name in ("pruning.list", "domain_regex.list", "domain_substitution.list"):
        url = f"{UG_BASE}/{tag}/{name}"
        try:
            content = fetch_text(url)
        except Exception as exc:
            print(f"Could not fetch {url}: {exc}", file=sys.stderr)
            return False
        (cfg_dir / name).write_text(content, encoding="utf-8")
        print(f"Updated config/ungoogled/{name} from {tag}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Only check for newer Chromium Stable")
    ap.add_argument("--set-version", default=None, help="Pin an explicit Chromium version")
    ap.add_argument("--apply", action="store_true", help="Update CHROMIUM_VERSION and REVISION")
    ap.add_argument("--refresh-lists", action="store_true", help="Also refresh ungoogled lists for <version>-1")
    args = ap.parse_args()

    current = (ROOT / "CHROMIUM_VERSION").read_text(encoding="utf-8").strip()
    latest = args.set_version or latest_stable_linux()
    is_newer = parse_version(latest) > parse_version(current)

    result = {
        "current": current,
        "latest": latest,
        "update_available": is_newer,
    }
    print(json.dumps(result))

    if args.check and not args.apply:
        return 0

    if args.apply and (is_newer or args.set_version):
        (ROOT / "CHROMIUM_VERSION").write_text(f"{latest}\n", encoding="utf-8")
        (ROOT / "REVISION").write_text("1\n", encoding="utf-8")
        print(f"Updated CHROMIUM_VERSION: {current} -> {latest}")
        if args.refresh_lists:
            refresh_ungoogled_lists(f"{latest}-1")
    return 0


if __name__ == "__main__":
    sys.exit(main())

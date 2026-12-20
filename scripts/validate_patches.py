#!/usr/bin/env python3
"""Validate patch series, manifest metadata, unified diff syntax, and orphan files."""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES_DIR = ROOT / "patches"
SERIES_PATH = PATCHES_DIR / "series"
MANIFEST_PATH = PATCHES_DIR / "manifest.json"
REQUIRED_KEYS = {"feature", "origin", "version", "license", "perf_impact"}


def check_diff_syntax(path: pathlib.Path) -> list[str]:
    errors = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    has_header = False
    has_hunk = False
    for idx, line in enumerate(lines, 1):
        if line.startswith("--- "):
            has_header = True
        elif line.startswith("@@ "):
            has_hunk = True
            if "@@" not in line[3:]:
                errors.append(f"{path.name}:{idx}: malformed hunk header: {line}")
    if not has_header or not has_hunk:
        errors.append(f"{path.name}: missing unified diff header or @@ hunk")
    return errors


def main() -> int:
    errors: list[str] = []
    if not SERIES_PATH.is_file():
        print(f"Missing {SERIES_PATH}", file=sys.stderr)
        return 1
    if not MANIFEST_PATH.is_file():
        print(f"Missing {MANIFEST_PATH}", file=sys.stderr)
        return 1

    series = [
        line.strip()
        for line in SERIES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        print("manifest.json must be a JSON object", file=sys.stderr)
        return 1

    seen = set()
    for rel in series:
        if rel in seen:
            errors.append(f"Duplicate series entry: {rel}")
        seen.add(rel)
        patch_file = PATCHES_DIR / rel
        if not patch_file.is_file():
            errors.append(f"Missing patch file in series: {rel}")
            continue
        errors.extend(check_diff_syntax(patch_file))
        meta = manifest.get(rel)
        if not isinstance(meta, dict):
            errors.append(f"Missing manifest.json entry for: {rel}")
            continue
        missing = REQUIRED_KEYS - set(meta.keys())
        if missing:
            errors.append(f"Manifest entry {rel} missing keys: {sorted(missing)}")

    # Check for orphan .patch files on disk
    disk_patches = sorted(
        str(p.relative_to(PATCHES_DIR))
        for p in PATCHES_DIR.rglob("*.patch")
    )
    for rel in disk_patches:
        if rel not in seen:
            errors.append(f"Orphan patch not listed in patches/series: {rel}")

    for extra_key in sorted(set(manifest.keys()) - seen):
        errors.append(f"Stale manifest.json key not in patches/series: {extra_key}")

    if errors:
        print(f"Validation FAILED with {len(errors)} error(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"Validation OK: {len(series)} patches in series, all present, syntax-checked, and attributed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

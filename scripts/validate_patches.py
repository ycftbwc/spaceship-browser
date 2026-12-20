#!/usr/bin/env python3
"""Validate patch series, manifest metadata, unified diff hunk counts, and orphan files."""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES_DIR = ROOT / "patches"
SERIES_PATH = PATCHES_DIR / "series"
MANIFEST_PATH = PATCHES_DIR / "manifest.json"
REQUIRED_KEYS = {"feature", "origin", "version", "license", "perf_impact"}
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def check_diff_syntax(path: pathlib.Path) -> list[str]:
    errors = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    has_header = False
    has_hunk = False
    in_hunk = False
    old_expected = new_expected = 0
    old_seen = new_seen = 0
    hunk_line = 0

    def close_hunk() -> None:
        nonlocal in_hunk
        if in_hunk and (old_seen != old_expected or new_seen != new_expected):
            errors.append(
                f"{path.name}:{hunk_line}: hunk count mismatch "
                f"(expected -{old_expected}/+{new_expected}, got -{old_seen}/+{new_seen})"
            )
        in_hunk = False

    for idx, line in enumerate(lines, 1):
        if line.startswith("--- "):
            close_hunk()
            has_header = True
            continue
        if line.startswith("+++ ") or line.startswith("diff --git "):
            close_hunk()
            continue
        m = HUNK_RE.match(line)
        if m:
            close_hunk()
            has_hunk = True
            in_hunk = True
            hunk_line = idx
            old_expected = int(m.group(2)) if m.group(2) is not None else 1
            new_expected = int(m.group(4)) if m.group(4) is not None else 1
            old_seen = 0
            new_seen = 0
            continue
        if in_hunk:
            if line.startswith("\\ No newline at end of file"):
                continue
            if line == "" and old_seen >= old_expected and new_seen >= new_expected:
                close_hunk()
                continue
            if line.startswith("-"):
                old_seen += 1
            elif line.startswith("+"):
                new_seen += 1
            elif line.startswith(" ") or line == "":
                old_seen += 1
                new_seen += 1
            else:
                close_hunk()
    close_hunk()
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

    disk_patches = sorted(str(p.relative_to(PATCHES_DIR)) for p in PATCHES_DIR.rglob("*.patch"))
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

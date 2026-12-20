#!/usr/bin/env python3
"""Apply binary pruning, ordered patch series, domain substitution, and generated assets."""

import argparse
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TREE_ENCODINGS = ("utf-8", "iso-8859-1")

# Contingent paths mirroring ungoogled-chromium's pruning semantics so official and prepared tarballs match cleanly.
CONTINGENT_PREFIXES = (
    "third_party/jetstream/",
    "third_party/speedometer/",
    "testing/location_tags.json",
    "buildtools/linux64/",
    "third_party/siso/cipd/",
    "third_party/ninja/",
    "third_party/llvm-build/",
    "third_party/rust-toolchain/",
    "build/linux/",
    "third_party/node/",
)


def prune_binaries(src_dir: pathlib.Path, pruning_list: pathlib.Path) -> int:
    if not pruning_list.exists():
        print(f"Skipping pruning (missing {pruning_list})")
        return 0
    removed = 0
    for raw in pruning_list.read_text(encoding="utf-8").splitlines():
        rel = raw.strip()
        if not rel or rel.startswith("#"):
            continue
        target = src_dir / rel
        if target.exists() or target.is_symlink():
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            else:
                target.unlink()
            removed += 1
    print(f"Pruned {removed} files/entries from {pruning_list.name}")
    return removed


def apply_domain_substitution(src_dir: pathlib.Path, regex_list: pathlib.Path, file_list: pathlib.Path) -> int:
    if not regex_list.exists() or not file_list.exists():
        print("Skipping domain substitution (list files missing)")
        return 0
    pairs = []
    for line in regex_list.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        pat, repl = line.split("#", 1)
        pairs.append((re.compile(pat), repl))

    modified = 0
    for raw in file_list.read_text(encoding="utf-8").splitlines():
        rel = raw.strip()
        if not rel:
            continue
        path = src_dir / rel
        if not path.is_file():
            continue
        raw_bytes = path.read_bytes()
        if not raw_bytes:
            continue
        text = None
        used_enc = None
        for enc in TREE_ENCODINGS:
            try:
                text = raw_bytes.decode(enc)
                used_enc = enc
                break
            except UnicodeDecodeError:
                continue
        if text is None or used_enc is None:
            raise UnicodeDecodeError("utf-8", raw_bytes[:32], 0, 1, f"Cannot decode {path}")
        new_text = text
        for rx, repl in pairs:
            new_text = rx.sub(repl, new_text)
        if new_text != text:
            if not os.access(path, os.W_OK):
                path.chmod(path.stat().st_mode | stat.S_IWUSR)
            path.write_text(new_text, encoding=used_enc)
            modified += 1
    print(f"Domain substitution updated {modified} files")
    return modified


def apply_patch_series(
    src_dir: pathlib.Path,
    series_file: pathlib.Path,
    patches_dir: pathlib.Path,
    continue_on_error: bool = False,
) -> list[tuple[str, str]]:
    failures: list[tuple[str, str]] = []
    entries = [
        line.strip()
        for line in series_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    patch_cmd = shutil.which("patch")
    for idx, rel in enumerate(entries, 1):
        patch_path = patches_dir / rel
        if not patch_path.is_file():
            msg = f"Missing patch file: {patch_path}"
            if continue_on_error:
                failures.append((rel, msg))
                continue
            raise FileNotFoundError(msg)

        # Check first with --dry-run (if patch binary) or git apply --check
        if patch_cmd:
            res = subprocess.run(
                [patch_cmd, "-p1", "--forward", "--batch", "--no-backup-if-mismatch", "-i", str(patch_path)],
                cwd=src_dir,
                text=True,
                capture_output=True,
            )
        else:
            res = subprocess.run(
                ["git", "apply", "--unsafe-paths", f"--directory={src_dir}", str(patch_path)],
                text=True,
                capture_output=True,
            )
        if res.returncode != 0:
            err = (res.stdout + "\n" + res.stderr).strip()
            print(f"[{idx}/{len(entries)}] FAIL: {rel}\n{err}", file=sys.stderr)
            failures.append((rel, err))
            if not continue_on_error:
                return failures
        else:
            if idx % 20 == 0 or idx == len(entries) or not rel.startswith("01-ungoogled/"):
                print(f"[{idx}/{len(entries)}] OK: {rel}")
    return failures


def copy_overlay(overlay_dir: pathlib.Path, src_dir: pathlib.Path) -> int:
    if not overlay_dir.is_dir():
        return 0
    copied = 0
    for f in overlay_dir.rglob("*"):
        if f.is_file():
            rel = f.relative_to(overlay_dir)
            dest = src_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
            copied += 1
    if copied:
        print(f"Copied {copied} overlay files into {src_dir}")
    return copied


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src-dir", type=pathlib.Path, default=ROOT / "build" / "src")
    ap.add_argument("--cache-dir", type=pathlib.Path, default=ROOT / "build" / "cache")
    ap.add_argument("--skip-prune", action="store_true")
    ap.add_argument("--skip-domsub", action="store_true")
    ap.add_argument("--skip-bangs", action="store_true")
    ap.add_argument("--continue-on-error", action="store_true")
    ap.add_argument("--failures-out", type=pathlib.Path, default=None)
    args = ap.parse_args()

    if not args.src_dir.is_dir():
        print(f"Source directory does not exist: {args.src_dir}", file=sys.stderr)
        return 2

    if not args.skip_prune:
        prune_binaries(args.src_dir, ROOT / "config" / "ungoogled" / "pruning.list")

    failures = apply_patch_series(
        args.src_dir,
        ROOT / "patches" / "series",
        ROOT / "patches",
        continue_on_error=args.continue_on_error,
    )

    if args.failures_out is not None:
        import json
        args.failures_out.parent.mkdir(parents=True, exist_ok=True)
        args.failures_out.write_text(
            json.dumps([{"patch": p, "error": e} for p, e in failures], indent=2),
            encoding="utf-8",
        )

    if failures:
        print(f"Patch application finished with {len(failures)} failure(s).", file=sys.stderr)
        return 1

    if not args.skip_domsub:
        apply_domain_substitution(
            args.src_dir,
            ROOT / "config" / "ungoogled" / "domain_regex.list",
            ROOT / "config" / "ungoogled" / "domain_substitution.list",
        )

    copy_overlay(ROOT / "overlay", args.src_dir)

    if not args.skip_bangs:
        bangs_json = args.cache_dir / "bangs.json"
        out_hdr = args.src_dir / "components" / "search_engines" / "spaceship_offline_bangs_data.h"
        if bangs_json.exists():
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "generate_bangs_header.py"), "--input", str(bangs_json), "--output", str(out_hdr)],
                check=True,
            )
        else:
            print(f"Warning: {bangs_json} missing; generating minimal fallback bangs header", file=sys.stderr)
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "generate_bangs_header.py"), "--fallback", "--output", str(out_hdr)],
                check=True,
            )

    print("All patches, domain substitutions, and generated headers applied cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

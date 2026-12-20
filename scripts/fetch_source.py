#!/usr/bin/env python3
"""Fetch and verify upstream Chromium source, PGO profile, and runtime dependencies."""

import argparse
import hashlib
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
USER_AGENT = "spaceship-browser-fetch/1.0"
UBLOCK_VERSION = "1.77.4"
UBLOCK_CRX_URL = f"https://github.com/gorhill/uBlock/releases/download/{UBLOCK_VERSION}/uBlock0_{UBLOCK_VERSION}.chromium.crx"
UBLOCK_CRX_SHA256 = "a61935b3d43bb6cae673aadb1f3ed25a26b6dcfa2b875d7b2fc97d8dafe2c807"
KAGI_BANGS_URL = "https://raw.githubusercontent.com/kagisearch/bangs/main/data/bangs.json"


def download(url: str, dest: pathlib.Path, retries: int = 4) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, length=1024 * 1024)
            tmp.replace(dest)
            return
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            if attempt == retries - 1:
                raise
            wait = 2 ** (attempt + 1)
            print(f"Download retry ({attempt + 1}/{retries}) for {url}: {exc}; sleeping {wait}s", file=sys.stderr)
            time.sleep(wait)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256_from_hashes(hashes_text: str, filename: str) -> str:
    for line in hashes_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].lower() == "sha256":
            if len(parts) == 2 or parts[2] == filename:
                return parts[1].lower()
    raise ValueError(f"Could not find sha256 entry for {filename}")


def verify_and_extract(url: str, hash_url: str, archive: pathlib.Path, src_dir: pathlib.Path) -> None:
    hash_file = archive.with_suffix(archive.suffix + ".hashes")
    if not hash_file.exists():
        print(f"Fetching hashes: {hash_url}")
        download(hash_url, hash_file)
    expected = parse_sha256_from_hashes(hash_file.read_text(encoding="utf-8"), archive.name)

    if archive.exists():
        actual = sha256_file(archive)
        if actual != expected:
            print(f"Cached {archive.name} hash mismatch ({actual} != {expected}); re-downloading")
            archive.unlink()

    if not archive.exists():
        print(f"Downloading {url}")
        download(url, archive)
        actual = sha256_file(archive)
        if actual != expected:
            archive.unlink(missing_ok=True)
            raise RuntimeError(f"SHA-256 mismatch for {archive.name}: {actual} != {expected}")
    print(f"Verified {archive.name} sha256={expected}")

    src_dir.mkdir(parents=True, exist_ok=True)
    print(f"Extracting {archive.name} -> {src_dir}")
    if archive.name.endswith(".tar.zst"):
        p1 = subprocess.Popen(["zstd", "-d", "-c", str(archive)], stdout=subprocess.PIPE)
        p2 = subprocess.run(["tar", "-xf", "-", "-C", str(src_dir), "--strip-components=1"], stdin=p1.stdout, check=True)
        p1.wait()
        if p1.returncode != 0 or p2.returncode != 0:
            raise RuntimeError(f"Extraction failed for {archive}")
    else:
        subprocess.run(["tar", "-xf", str(archive), "-C", str(src_dir), "--strip-components=1"], check=True)


def fetch_chromium(version: str, mode: str, cache_dir: pathlib.Path, src_dir: pathlib.Path, keep_archives: bool) -> None:
    if mode == "prepared":
        base_url = f"https://tarballs.imput.net/chromium-{version}"
        gh_hash_base = f"https://github.com/imputnet/chromium-tarballs/releases/download/chromium-{version}"
        for part in ("base", "linux-x64"):
            fname = f"chromium-{version}-{part}.tar.zst"
            arch = cache_dir / fname
            verify_and_extract(f"{base_url}/{fname}", f"{gh_hash_base}/{fname}.hashes", arch, src_dir)
            if not keep_archives:
                arch.unlink(missing_ok=True)
    elif mode == "official":
        fname = f"chromium-{version}-lite.tar.xz"
        base_url = "https://commondatastorage.googleapis.com/chromium-browser-official"
        arch = cache_dir / fname
        verify_and_extract(f"{base_url}/{fname}", f"{base_url}/{fname}.hashes", arch, src_dir)
        if not keep_archives:
            arch.unlink(missing_ok=True)
    else:
        raise ValueError(f"Unsupported source mode: {mode}")


def fetch_pgo(src_dir: pathlib.Path) -> None:
    pgo_txt = src_dir / "chrome" / "build" / "linux.pgo.txt"
    if not pgo_txt.exists():
        raise FileNotFoundError(f"Missing {pgo_txt}")
    profile_name = pgo_txt.read_text(encoding="utf-8").strip()
    dest = src_dir / "chrome" / "build" / "pgo_profiles" / profile_name
    if dest.exists():
        print(f"PGO profile already present: {dest}")
        return
    url = f"https://storage.googleapis.com/chromium-optimization-profiles/pgo_profiles/{profile_name}"
    print(f"Downloading upstream PGO profile: {url}")
    download(url, dest)
    print(f"Saved PGO profile ({dest.stat().st_size} bytes)")


def fetch_deps(cache_dir: pathlib.Path, src_dir: pathlib.Path) -> None:
    crx_dest = src_dir / "chrome" / "browser" / "resources" / "preinstalled_extensions" / f"uBlock0_{UBLOCK_VERSION}.crx"
    crx_cache = cache_dir / f"uBlock0_{UBLOCK_VERSION}.chromium.crx"
    if not crx_cache.exists() or sha256_file(crx_cache) != UBLOCK_CRX_SHA256:
        print(f"Downloading uBlock Origin CRX {UBLOCK_VERSION}")
        download(UBLOCK_CRX_URL, crx_cache)
    if sha256_file(crx_cache) != UBLOCK_CRX_SHA256:
        raise RuntimeError(f"uBlock CRX SHA-256 mismatch: {sha256_file(crx_cache)} != {UBLOCK_CRX_SHA256}")
    magic = crx_cache.read_bytes()[:4]
    if magic != b"Cr24":
        raise RuntimeError(f"Invalid CRX header {magic!r} for {crx_cache}")
    crx_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(crx_cache, crx_dest)
    print(f"Placed {crx_dest} (sha256={sha256_file(crx_dest)})")

    bangs_cache = cache_dir / "bangs.json"
    if not bangs_cache.exists():
        print("Downloading kagisearch/bangs data/bangs.json")
        download(KAGI_BANGS_URL, bangs_cache)
    print(f"Cached bangs.json ({bangs_cache.stat().st_size} bytes)")


def main() -> int:
    default_ver = (ROOT / "CHROMIUM_VERSION").read_text(encoding="utf-8").strip()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", default=default_ver)
    ap.add_argument("--source-mode", choices=("prepared", "official", "none"), default="prepared")
    ap.add_argument("--cache-dir", type=pathlib.Path, default=ROOT / "build" / "cache")
    ap.add_argument("--src-dir", type=pathlib.Path, default=ROOT / "build" / "src")
    ap.add_argument("--pgo", action="store_true", help="Download upstream Linux PGO profile")
    ap.add_argument("--deps", action="store_true", help="Download uBlock Origin CRX and Kagi bangs JSON")
    ap.add_argument("--keep-archives", action="store_true", help="Keep downloaded tarballs after extraction")
    args = ap.parse_args()

    args.cache_dir.mkdir(parents=True, exist_ok=True)
    if args.source_mode != "none":
        fetch_chromium(args.version, args.source_mode, args.cache_dir, args.src_dir, args.keep_archives)
    if args.pgo:
        fetch_pgo(args.src_dir)
    if args.deps:
        fetch_deps(args.cache_dir, args.src_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())

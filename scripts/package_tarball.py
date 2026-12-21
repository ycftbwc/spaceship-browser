#!/usr/bin/env python3
"""Package built Spaceship Browser Linux x86_64 binaries into a stripped release tarball."""

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

SHIPPED_FILES = [
    "chrome",
    "chrome_crashpad_handler",
    "chrome_100_percent.pak",
    "chrome_200_percent.pak",
    "icudtl.dat",
    "resources.pak",
    "v8_context_snapshot.bin",
    "libEGL.so",
    "libGLESv2.so",
    "libvk_swiftshader.so",
    "vk_swiftshader_icd.json",
    "libvulkan.so.1",
    "libqt5_shim.so",
    "libqt6_shim.so",
]

OPTIONAL_FILES = [
    "chrome_sandbox",
    "product_logo_256.png",
    "xdg-mime",
    "xdg-settings",
]


def is_elf(path: pathlib.Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def find_strip_tool(src_dir: pathlib.Path) -> list[str]:
    llvm_strip = src_dir / "third_party" / "llvm-build" / "Release+Asserts" / "bin" / "llvm-strip"
    if llvm_strip.is_file():
        return [str(llvm_strip), "--strip-unneeded"]
    eu_strip = shutil.which("eu-strip")
    if eu_strip:
        return [eu_strip]
    strip_bin = shutil.which("strip")
    if strip_bin:
        return [strip_bin, "--strip-unneeded"]
    raise RuntimeError("No strip tool found")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src-dir", type=pathlib.Path, default=ROOT / "build" / "src")
    ap.add_argument("--out-dir", type=str, default="out/Default")
    ap.add_argument("--dist-dir", type=pathlib.Path, default=ROOT / "dist")
    ap.add_argument("--isa", choices=("x86-64-v2", "x86-64-v3"), default="x86-64-v2")
    args = ap.parse_args()

    version = (ROOT / "CHROMIUM_VERSION").read_text(encoding="utf-8").strip()
    revision = (ROOT / "REVISION").read_text(encoding="utf-8").strip()
    build_out = args.src_dir / args.out_dir
    if not (build_out / "chrome").is_file():
        raise FileNotFoundError(f"Missing built binary: {build_out / 'chrome'}")

    pkg_name = f"spaceship-browser-{version}-{revision}-linux-{args.isa}"
    stage_dir = args.dist_dir / pkg_name
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    for rel in SHIPPED_FILES:
        src = build_out / rel
        if not src.exists():
            raise FileNotFoundError(f"Missing shipped build file: {src}")
        shutil.copy2(src, stage_dir / rel)

    for rel in OPTIONAL_FILES:
        src = build_out / rel
        if src.exists():
            shutil.copy2(src, stage_dir / rel)

    locales_src = build_out / "locales"
    locales_dst = stage_dir / "locales"
    locales_dst.mkdir(parents=True, exist_ok=True)
    for pak in locales_src.glob("*.pak"):
        shutil.copy2(pak, locales_dst / pak.name)

    # Copy launcher wrapper and desktop metadata if present
    pkg_assets = ROOT / "package"
    if (pkg_assets / "spaceship-browser.sh").is_file():
        shutil.copy2(pkg_assets / "spaceship-browser.sh", stage_dir / "spaceship-browser")
        (stage_dir / "spaceship-browser").chmod(0o755)
    if (pkg_assets / "spaceship-browser.desktop").is_file():
        shutil.copy2(pkg_assets / "spaceship-browser.desktop", stage_dir / "spaceship-browser.desktop")

    strip_cmd = find_strip_tool(args.src_dir)
    elfs = [p for p in stage_dir.rglob("*") if p.is_file() and is_elf(p)]
    for elf in elfs:
        subprocess.run([*strip_cmd, str(elf)], check=True)

    args.dist_dir.mkdir(parents=True, exist_ok=True)
    tarball = args.dist_dir / f"{pkg_name}.tar.xz"
    # Stream tar | xz -T0 -6 so CI finishes quickly with strong compression
    p1 = subprocess.Popen(["tar", "-C", str(args.dist_dir), "-cf", "-", pkg_name], stdout=subprocess.PIPE)
    with open(tarball, "wb") as out_f:
        p2 = subprocess.run(["xz", "-T0", "-6", "-c"], stdin=p1.stdout, stdout=out_f, check=True)
    p1.wait()
    if p1.returncode != 0 or p2.returncode != 0:
        raise RuntimeError("Tarball compression failed")

    h = hashlib.sha256()
    with open(tarball, "rb") as f:
        while chunk := f.read(4 * 1024 * 1024):
            h.update(chunk)
    digest = h.hexdigest()
    sha_file = args.dist_dir / f"{tarball.name}.sha256"
    sha_file.write_text(f"{digest}  {tarball.name}\n", encoding="utf-8")

    unpacked_bytes = sum(p.stat().st_size for p in stage_dir.rglob("*") if p.is_file())
    metrics = {
        "package_name": pkg_name,
        "tarball": tarball.name,
        "tarball_bytes": tarball.stat().st_size,
        "unpacked_bytes": unpacked_bytes,
        "chrome_binary_bytes": (stage_dir / "chrome").stat().st_size,
        "sha256": digest,
        "isa": args.isa,
    }
    (args.dist_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(stage_dir)
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

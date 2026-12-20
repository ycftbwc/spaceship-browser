#!/usr/bin/env python3
"""Generate out/<dir>/args.gn from base, ISA, PGO, and fallback-rung settings."""

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def find_pgo_profile(src_dir: pathlib.Path) -> str | None:
    pgo_txt = src_dir / "chrome" / "build" / "linux.pgo.txt"
    pgo_dir = src_dir / "chrome" / "build" / "pgo_profiles"
    if pgo_txt.is_file():
        name = pgo_txt.read_text(encoding="utf-8").strip()
        if (pgo_dir / name).is_file():
            return f"//chrome/build/pgo_profiles/{name}"
    if pgo_dir.is_dir():
        profs = sorted(pgo_dir.glob("*.profdata"))
        if profs:
            return f"//chrome/build/pgo_profiles/{profs[0].name}"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src-dir", type=pathlib.Path, default=ROOT / "build" / "src")
    ap.add_argument("--out-dir", type=str, default="out/Default")
    ap.add_argument("--isa", choices=("x86-64-v2", "x86-64-v3"), default="x86-64-v2")
    ap.add_argument("--fallback-rung", type=int, choices=(0, 1, 2, 3), default=0)
    ap.add_argument("--no-pgo", action="store_true", help="Disable PGO (useful for fast gn gen validation)")
    args = ap.parse_args()

    base_gn = (ROOT / "config" / "flags.base.gn").read_text(encoding="utf-8")
    isa_gn = (ROOT / "config" / f"flags.{args.isa}.gn").read_text(encoding="utf-8")

    extra = []
    if args.no_pgo:
        extra.append("chrome_pgo_phase = 0")
    else:
        pgo_path = find_pgo_profile(args.src_dir)
        if pgo_path:
            extra.append(f'pgo_data_path = "{pgo_path}"')
        else:
            print("Warning: PGO profile not found; disabling PGO phase", file=sys.stderr)
            extra.append("chrome_pgo_phase = 0")

    # Fallback ladder (only used if a higher rung fails CI after real attempt)
    if args.fallback_rung == 1:
        extra.append("# Fallback Rung 1: lower ThinLTO parallelism for 16 GB RAM runners")
        extra.append('spaceship_thinlto_jobs = "2"')
    elif args.fallback_rung == 2:
        extra.append("# Fallback Rung 2: ThinLTO on fewer/primary targets (disable LTO opt pass)")
        extra.append('spaceship_thinlto_jobs = "1"')
        extra.append("thin_lto_enable_optimizations = false")
    elif args.fallback_rung == 3:
        extra.append("# Fallback Rung 3: Upstream PGO without ThinLTO")
        extra.append("use_thin_lto = false")
        extra.append("thin_lto_enable_optimizations = false")

    out_path = args.src_dir / args.out_dir / "args.gn"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined = (
        base_gn.rstrip()
        + "\n\n# --- ISA Configuration ---\n"
        + isa_gn.rstrip()
        + "\n\n# --- Runtime / PGO / Fallback Overrides ---\n"
        + "\n".join(extra)
        + "\n"
    )
    out_path.write_text(combined, encoding="utf-8")
    print(f"Wrote {out_path} (isa={args.isa}, fallback_rung={args.fallback_rung})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

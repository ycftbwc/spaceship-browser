# Spaceship Browser

A maintainable, patch-based soft fork of Google Chromium for Linux (`x86_64`, baseline `x86-64-v2` with optional `x86-64-v3`), tuned strictly with **Performance > Security > Privacy**.

## Architecture

Spaceship Browser stores **no Chromium source tree** in git. Everything is layered cleanly on top of a pinned Chromium Stable tag (`CHROMIUM_VERSION`):

```
config/
  flags.base.gn         # Official build, ThinLTO, PGO, stripped symbols, zero-perf-loss flags
  flags.x86-64-v2.gn    # Baseline x86-64-v2 ISA target
  flags.x86-64-v3.gn    # Optional x86-64-v3 (AVX2/FMA/BMI2) ISA target
  ungoogled/            # pruning.list, domain_regex.list, domain_substitution.list
patches/
  01-ungoogled/         # Degoogling, MV2 support, core UI flags (ungoogled-chromium, BSD-3-Clause)
  02-performance/       # x86-64 ISA, ThinLTO import/O2 tuning, parallel downloads, loading priority
  03-hardening/         # Zero-cost sandboxing & privacy hardening (Trivalent, Apache-2.0)
  04-helium/            # Offline Kagi search bangs + curated Helium UI refinements (BSD-3-Clause + GPL-3.0)
  05-shields-ublock/    # Bundled MV2 uBlock Origin + Shields-style defaults (3P cookies, HTTPS, GPC)
  series                # Authoritative ordered patch list
  manifest.json         # Per-patch feature, origin, pinned version, license, and perf-impact registry
scripts/                # Stdlib-only Python 3 + Bash build, validation, update, packaging & CI scripts
```

## How to Add or Update a Patch

1. Place the `.patch` file under the appropriate `patches/0X-<layer>/` directory. Keep each patch small and focused on one feature.
2. Add its relative path to `patches/series` in the exact application order.
3. Add a metadata entry to `patches/manifest.json` (`feature`, `origin`, `version`, `license`, `perf_impact`).
4. Run `python3 scripts/validate_patches.py` to verify syntax, series ordering, and attribution.
5. Push to `main` or open a PR to run the fast `validate.yml` workflow (applies all patches to Chromium source and validates `gn gen --fail-on-unused-args`).

## Updating to a New Chromium Release

- Automatic: `.github/workflows/upstream-check.yml` checks Chromium Dash daily and attempts `scripts/apply_patches.py --continue-on-error` against the new official source tarball, opening an issue listing any failing patches.
- Manual:
  ```bash
  python3 scripts/update_upstream.py --apply --refresh-lists
  ```
  Then verify with `validate.yml` before dispatching a full build.

## How to Cut a Release

1. Ensure `validate.yml` is green on `main`.
2. In GitHub Actions, run **Full Chained Build** (`build.yml`) with:
   - `isa`: `x86-64-v2` (default) or `x86-64-v3`
   - `fallback_rung`: `0` (default: Official + PGO + Full ThinLTO)
   - `publish_release`: `true`
   - `release_tag`: optional override (defaults to `v<CHROMIUM_VERSION>-<REVISION>-<isa>`)
3. The chained workflow runs `prep` -> `compile_01..08` -> isolated `link` -> `release` (smoke tests + GitHub Release tarball + `.sha256` upload).

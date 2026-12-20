# Spaceship Browser — Progress Tracker

## Current Phase
- **Phase 3** (Writing repo, build config, patch layers, and pending CI workflows without triggering CI).

## Step Status
- [x] Phase 1: Research & version pin (`159.0.8154.112`)
- [x] Phase 2.1: Repo scaffold, scripts, LICENSE, README, DECISIONS, PROGRESS
- [x] Phase 2.2: Build configuration (`config/flags.*.gn`)
- [x] Phase 2.3: Layer 1 — Degoogling (`patches/01-ungoogled/`)
- [x] Phase 2.4: Layer 2 — Performance optimizations (`patches/02-performance/`)
- [x] Phase 2.5: Layer 3 — Zero-cost hardening (`patches/03-hardening/`)
- [x] Phase 2.6: Layer 4 — Helium offline bangs & UI (`patches/04-helium/`)
- [x] Phase 2.7: Layer 5 — uBlock Origin MV2 & Shields privacy (`patches/05-shields-ublock/`)
- [x] Phase 2.8: Pending CI workflows in `ci-pending/` & push to GitHub
- [x] Phase 3.1: Activate `.github/workflows/` & green `validate.yml`
- [ ] Phase 3.2: Full chained build & GitHub Release tarball (`x86-64-v2`)
- [ ] Phase 3.3: Headless benchmarks & `x86-64-v3` evaluation

## Verification Matrix
- Scripts syntax (`py_compile`): **VERIFIED (local)**
- Patch manifest & diff validation (`validate_patches.py`): **VERIFIED (local, 134 patches)**
- Patch application + `gn gen` (`validate.yml`): **VERIFIED (run 50649613506, 134/134 patches + v2/v3 gn gen)**
- Full chained build & link (`build.yml`): **UNVERIFIED**
- Release smoke test & packaging: **UNVERIFIED**
- Headless benchmarks (`benchmark.yml`): **UNVERIFIED**

## Next Action
Complete Step 2.1 commit, then proceed to Step 2.2 (`config/flags.*.gn`).

# Spaceship Browser — Progress Tracker

## Current Phase
- **Phase 3.2**: Full chained build running on GitHub Actions (`build.yml`).

## Active CI Run
- **Workflow**: `.github/workflows/build.yml`
- **Run ID**: `50651165617` (`https://github.com/ycftbwc/spaceship-browser/actions/runs/50651165617`)
- **Commit**: `d015f41`
- **Config**: `isa=x86-64-v2`, `fallback_rung=0` (Official + Upstream PGO + Full ThinLTO), `publish_release=true`
- **Prep Job**: `156292825700` completed/success (5m06s)
- **Compile Slice 01**: `156295174624` started at `2026-12-20T16:42:38Z`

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
- [ ] Phase 3.2: Full chained build & GitHub Release tarball (`x86-64-v2`) — *in progress (`50651165617`)*
- [ ] Phase 3.3: Headless benchmarks & `x86-64-v3` evaluation

## Verification Matrix
- Scripts syntax (`py_compile`): **VERIFIED (local)**
- Patch manifest & diff validation (`validate_patches.py`): **VERIFIED (local, 134 patches)**
- Patch application + `gn gen` (`validate.yml`): **VERIFIED (run 50649613506, 134/134 patches + v2/v3 gn gen)**
- Full chained build & link (`build.yml`): **IN PROGRESS (run 50651165617)**
- Release smoke test & packaging: **UNVERIFIED**
- Headless benchmarks (`benchmark.yml`): **UNVERIFIED**

## Resume Instructions (After `build.yml` `50651165617` Completes)
1. Inspect `build.yml` run `50651165617` outcome via GitHub REST API (`repos/ycftbwc/spaceship-browser/actions/runs/50651165617/jobs`).
2. If any compile/link job failed: download logs, fix patch/GN or step down `fallback_rung` (recording CI failure evidence in `DECISIONS.md`), validate via `validate.yml`, and re-dispatch `build.yml`.
3. If `link` & `release` succeeded: confirm GitHub Release `v159.0.8154.112-1-x86-64-v2` and smoke test pass, then dispatch `.github/workflows/benchmark.yml` (`spaceship_tag=v159.0.8154.112-1-x86-64-v2`, `reference_tag=159.0.8154.112-1`, `runs=5`), download `benchmark-results` artifact into `benchmarks/`, commit results, evaluate `x86-64-v3`, update `DECISIONS.md`/`PROGRESS.md` + `/home/user/agentcontext`, and output Final Report.

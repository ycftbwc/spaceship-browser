# Architectural & Engineering Decisions

This file records technical decisions, priority-rule evaluations (`Performance > Security > Privacy`), license compatibility analysis, and any CI build/benchmark evidence.

## 1. Pinned Chromium Base Version: `159.0.8154.112`

- Selected **Chromium `159.0.8154.112`** (Linux Stable channel as of 2026-12-20).
- Upstream alignment verified across all source forks:
  - `ungoogled-software/ungoogled-chromium`: tag `159.0.8154.112-1` (commit `f14b2da7fa`, BSD-3-Clause)
  - `imputnet/helium`: tag `0.23.4` (commit `e90dedf85e`, GPL-3.0, targets `159.0.8154.112`)
  - `imputnet/helium-linux`: tag `0.23.4.1` (targets `159.0.8154.112`)
  - `secureblue/Trivalent`: `live` / tag `159.0.8154.112-449385-x86_64` (commit `83aec3c7ab`)
  - `Alex313031/Thorium`: `M159.0.8154.74` (`main`, BSD-3-Clause)
- Upstream Linux PGO profile (`chrome/build/linux.pgo.txt`): `chrome-linux-8154-1797443776-e37e7b4a006b9ca81ee8d0fbd3ab144f66754746-9198c7ac1c942f15c86cdf7a60f9068ced03e7db.profdata` (verified HTTP 200).

## 2. Priority Rule Audit (`Performance > Security > Privacy`)

| Feature / Setting | Measurable Performance / Memory Cost | Spaceship Decision |
|---|---|---|
| **Control Flow Integrity (`is_cfi`, `use_cfi_icall`, `use_cfi_cast`)** | Chromium CFI overhead benchmarks report ~2.81% median (up to 12.23% max) on `blink_perf.layout` and ~5%–7.5% binary code-size bloat. | **Disabled** (`is_cfi = false`, `use_cfi_icall = false`, `use_cfi_cast = false`). |
| **MiraclePtr / BackupRefPtr (`enable_backup_ref_ptr_support`)** | Adds 4-byte metadata per PartitionAlloc allocation + atomic refcount inc/dec on `raw_ptr<T>` copy/move/destroy + quarantine delay. | **Disabled if clean** (`enable_backup_ref_ptr_support = false`), subject to Chromium 159 `gn gen`/compile verification. |
| **V8 JIT (TurboFan, Maglev, Sparkplug, WASM SIMD256)** | Disabling JIT (as Trivalent does by default) destroys JS throughput by >5x–10x on Speedometer/JetStream. | **Enabled at max performance** (`v8_enable_fast_torque = true`, `v8_enable_maglev = true`, `v8_enable_turbofan = true`, `v8_enable_wasm_simd256_revec = true`). Trivalent's `adjust-jit-controls.patch` (JIT-off default) is **excluded** (ungoogled-chromium provides an opt-in `--disable-jit` flag instead). |
| **Strict Origin Isolation / Site-per-process** | USENIX Security '19 (`sec19-reis.pdf`) measured 9%–13% RAM overhead and up to ~2.25% load latency overhead for Site Isolation. | Keep Chromium's default desktop Site Isolation, and **exclude** Vanadium/Trivalent's aggressive per-document/origin-keyed isolation expansions (`Enable-strict-origin-isolation-by-default`, `Enable-origin-keyed-process-isolation-by-default`) so we do not add extra renderer-process overhead. |
| **Trivalent compiler hardening (`-ftrivial-auto-var-init=zero`, `-fstack-clash-protection`, `-mharden-sls=all`, `-D_GLIBCXX_ASSERTIONS`)** | Stack zero-init & SLS hardening (`-mharden-sls=all` inserts `INT3` speculation barriers after every indirect jump/ret) and libstdc++ bounds assertions add measurable branch/CPU overhead on hot paths. | **Excluded** from `patches/03-hardening/`. Instead we take zero-runtime-cost Trivalent patches (network service sandbox GSSAPI removal, PDF JS off, strict popup blocking, `window.name` clearing, cross-origin referrer clearing, global shortcuts portal disable, background mode off). |
| **uBlock Origin MV2 vs uBlock Origin Lite (MV3)** | Bundling full MV2 uBlock Origin (`1.77.4`) via `extensions-manifestv2.patch` + preinstalled CRX gives full dynamic filtering, CNAME/scriptlet/cosmetic parity with zero custom Rust/C++ adblock engine maintenance. In contrast, MV3 uBO Lite lacks dynamic filtering, custom filter lists, and full scriptlet flexibility. | **Chosen: Full uBlock Origin (MV2, `1.77.4`)** bundled as a preinstalled CRX (`patches/05-shields-ublock/preinstall-ublock-origin.patch`) enabled by `extensions-manifestv2.patch`. |
| **Helium Offline Bangs** | Helium's upstream `TemplateURLBangManager` fetches bangs JSON at runtime over the network from Helium Services. | **Adapted to 100% offline**: `scripts/generate_bangs_header.py` compiles MIT `kagisearch/bangs` (`data/bangs.json`, 10,800+ entries) into a sorted `constexpr` array in `.rodata` (`O(log N)` binary search, zero runtime network calls, zero startup JSON parse cost). |
| **Compiler / Linker ISA (`x86-64-v2` vs `x86-64-v3`)** | `x86-64-v2` adds SSE4.2/POPCNT/SSSE3 safely for all post-2009 x64 CPUs; `x86-64-v3` adds AVX2/FMA/BMI2 (can improve SIMD/crypto/video workloads, optional build target). | **Default `x86-64-v2`** (`spaceship_x86_isa = "x86-64-v2"`), optional `x86-64-v3` config + workflow input. Publish `x86-64-v3` asset only if CI benchmarks show a clear win. |

## 3. Licensing Decisions

- Our original scripts, GN configs, and original patches are **BSD-3-Clause** (`LICENSE`).
- **Excluded `GPL-2.0-only` patches**: GrapheneOS Vanadium patches (`patches/third_party/vanadium/` inside `secureblue/Trivalent`) are `GPL-2.0-only`, which is incompatible with `GPL-3.0` components (`imputnet/helium` UI patches and `gorhill/uBlock`). Therefore all Vanadium `GPL-2.0-only` patches were excluded; all hardening patches in `patches/03-hardening/` come solely from Trivalent's `patches/trivalent/` directory (**Apache-2.0**), which is compatible with both BSD-3-Clause and GPL-3.0.
- Imported Helium UI patches (`patches/04-helium/`) carry **GPL-3.0** attribution; bundled `uBlock0_1.77.4.chromium.crx` is **GPL-3.0**; `kagisearch/bangs` data is **MIT**; `ungoogled-chromium` and `Thorium` references are **BSD-3-Clause**. Full registry in `THIRD_PARTY_LICENSES.md` and `patches/manifest.json`.

## 4. Free GitHub Actions Build Architecture

- Verified GitHub-hosted public `ubuntu-24.04` limits: 4 vCPU, 16 GB RAM, 6-hour job timeout, 10 GB cache limit per repo, 2 GiB max per Release asset (unlimited total release storage for public repos).
- **Intermediate State Transfer**: Because `out/Default` exceeds the 10 GB Actions cache limit, `scripts/ci_state.py` streams `out/Default` through `zstd -T0 -3` split into `<=1800 MiB` chunks onto a temporary draft GitHub Release (`ci-state-<run_id>`), which is deleted automatically in the final `if: always()` cleanup job.
- **Deterministic Source Timestamps**: Every job touches source files outside `out/` to fixed mtime `2020-01-01T00:00:00Z` after extraction/patching so Ninja never invalidates restored `.o` files across chained jobs.
- **Fallback Ladder** (never drop a rung without a failed CI run recorded below):
  - **Rung 0 (Default)**: Official build + Upstream PGO + Full ThinLTO (`spaceship_thinlto_jobs="all"`, `thin_lto_enable_optimizations=true`).
  - **Rung 1**: Lower ThinLTO parallelism (`spaceship_thinlto_jobs="2"`) + 24 GB swap.
  - **Rung 2**: ThinLTO on fewer/primary targets (`thin_lto_enable_optimizations=false`, `spaceship_thinlto_jobs="1"`).
  - **Rung 3**: Upstream PGO without LTO (`use_thin_lto=false`).

## 5. Build & Benchmark Log

- **Run `50651165617` (2026-12-20/21, Rung 0, `x86-64-v2`)**:
  - `prep` (`156292825700`): succeeded in `6m 54s`.
  - `compile_01` (`156295174624`) + `compile_02` (`156388664503`): full Chromium `159.0.8154.112` + 134 patches compiled with zero errors in `7h 50m 56s` across 2 slices (`4h 40m` + `3h 10m`).
  - `link` (`156451605238`): isolated Rung 0 ThinLTO link (`--lto-O2`, `import_instr_limit=50`, `-O3`, upstream PGO, `--thinlto-jobs=all`) **succeeded in `24m 41s` with `11.51 GB` peak RSS** (`11,507,564 KB`), proving Rung 0 fits inside free 16 GB GitHub-hosted runners without needing fallback rungs.
  - Packaging failed in `scripts/package_tarball.py` solely because `xdg-mime` and `xdg-settings` are not produced by the `chrome` Ninja target; moved them to `OPTIONAL_FILES` and updated `build.yml` to preserve draft state on `link` failure (`resume_state_tag`) + install headless runtime deps before smoke testing.
- *Pending clean repackage/release & `benchmark.yml` verification.*

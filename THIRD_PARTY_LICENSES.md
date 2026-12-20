# Third-Party Licenses & Attributions

Spaceship Browser is a patch-based soft fork of Google Chromium. Our own scripts, build configuration, and original patches are licensed under **BSD-3-Clause** (see `LICENSE`). Imported third-party patches and bundled assets retain their respective upstream licenses:

| Component / Layer | Upstream Project | Pinned Ref / Commit | License |
|---|---|---|---|
| Base Browser | Google Chromium | `159.0.8154.112` | BSD-3-Clause (and Chromium bundled third-party licenses) |
| Degoogling & MV2 Patches (`patches/01-ungoogled/`) | `ungoogled-software/ungoogled-chromium` | `159.0.8154.112-1` (`f14b2da7fa`) | BSD-3-Clause |
| Performance Tuning Inspiration (`patches/02-performance/`) | `Alex313031/Thorium` | `M159.0.8154.74` (`5457143477`) | BSD-3-Clause |
| Zero-Cost Hardening (`patches/03-hardening/`, parallel download) | `secureblue/Trivalent` (`patches/trivalent/`) | `live` (`83aec3c7ab`) | Apache-2.0 |
| Helium UI Patches (`patches/04-helium/`) | `imputnet/helium` | `0.23.4` (`e90dedf85e`) | GPL-3.0 |
| Offline Bangs Catalogue Data | `kagisearch/bangs` (`data/bangs.json`) | `main` | MIT |
| Ad & Tracker Blocker | `gorhill/uBlock` (`uBlock0_1.77.4.chromium.crx`) | `1.77.4` | GPL-3.0 |
| Prepared Chromium Build Tarballs (CI) | `imputnet/chromium-tarballs` | `chromium-159.0.8154.112` | GPL-3.0 (packaging scripts) / Chromium BSD-3-Clause |

Notes:
- GrapheneOS Vanadium patches (`patches/third_party/vanadium/` in Trivalent) are licensed under `GPL-2.0-only` and are intentionally **excluded** to avoid license conflicts with GPL-3.0 components (`imputnet/helium` UI patches and `gorhill/uBlock`).
- Details on license compatibility are recorded in `DECISIONS.md`.

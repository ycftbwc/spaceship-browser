#!/usr/bin/env bash
set -euo pipefail

# Helper for chained pre-link compilation jobs in build.yml.
SRC_DIR="${1:?src_dir}"
OUT_DIR="${2:-out/Default}"
TIMEOUT_SEC="${3:-16500}" # 4h35m (< 6h runner limit)

NINJA="${SRC_DIR}/third_party/ninja/ninja"
if [ ! -x "$NINJA" ]; then
  NINJA="$(command -v ninja)"
fi

# Collect all direct inputs of final `chrome` binary plus existing shipped runtime targets,
# leaving only the final ThinLTO `chrome` link for the isolated `link` job.
python3 - "$NINJA" "${SRC_DIR}/${OUT_DIR}" <<'PY'
import pathlib, subprocess, sys

ninja, build_dir = sys.argv[1], pathlib.Path(sys.argv[2])
proc = subprocess.run([ninja, "-C", str(build_dir), "-t", "query", "chrome"], text=True, capture_output=True, check=True)
targets = []
in_inputs = False
for raw in proc.stdout.splitlines():
    stripped = raw.strip()
    if stripped.startswith("input:"):
        in_inputs = True
        continue
    if stripped.startswith("outputs:"):
        break
    if in_inputs and stripped:
        if stripped.startswith("||"):
            continue
        if stripped.startswith("| "):
            targets.append(stripped[2:].strip())
        else:
            targets.append(stripped)

assert len(targets) > 100, f"Expected >100 chrome link inputs, parsed {len(targets)}"

all_graph = subprocess.run([ninja, "-C", str(build_dir), "-t", "targets", "all"], text=True, capture_output=True, check=True)
known = {line.split(":", 1)[0].strip() for line in all_graph.stdout.splitlines() if ":" in line}

extra_runtime = [
    "chrome_crashpad_handler",
    "libEGL.so",
    "libGLESv2.so",
    "libvk_swiftshader.so",
    "vk_swiftshader_icd.json",
    "libvulkan.so.1",
    "libqt5_shim.so",
    "libqt6_shim.so",
    "v8_context_snapshot.bin",
    "chrome_100_percent.pak",
    "chrome_200_percent.pak",
    "resources.pak",
    "icudtl.dat",
    "xdg-mime",
    "xdg-settings",
]
valid_extra = [t for t in extra_runtime if t in known]
all_targets = list(dict.fromkeys([*targets, *valid_extra]))

def ninja_esc(s: str) -> str:
    return s.replace("$", "$$").replace(":", "$:").replace(" ", "$ ")

prelink_file = build_dir / "build_prelink.ninja"
lines = [
    "include build.ninja",
    "build spaceship_prelink: phony " + " ".join(ninja_esc(t) for t in all_targets),
]
prelink_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"Wrote {prelink_file} with {len(all_targets)} pre-link targets ({len(targets)} chrome inputs + {len(valid_extra)} runtime targets)")
PY

set +e
timeout -k 3m -s INT "${TIMEOUT_SEC}s" "$NINJA" -C "${SRC_DIR}/${OUT_DIR}" -f build_prelink.ninja -j 4 spaceship_prelink
rc=$?
set -e

if [ "$rc" -eq 0 ]; then
  echo "status=compiled" >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
elif [ "$rc" -eq 124 ]; then
  echo "Pre-link compile hit ${TIMEOUT_SEC}s slice timeout; handing off to next job."
  echo "status=running" >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
else
  echo "Pre-link compile failed with exit code ${rc}" >&2
  exit "$rc"
fi

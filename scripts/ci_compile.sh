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

# Collect all direct inputs of final `chrome` binary plus runtime shipped targets,
# leaving only the final ThinLTO `chrome` link for the isolated `link` job.
TARGETS_FILE="/tmp/spaceship_prelink_targets.txt"
python3 - "$NINJA" "$SRC_DIR" "$OUT_DIR" "$TARGETS_FILE" <<'PY'
import pathlib, subprocess, sys

ninja, src_dir, out_dir, out_file = sys.argv[1:]
proc = subprocess.run([ninja, "-C", str(pathlib.Path(src_dir) / out_dir), "-t", "query", "chrome"], text=True, capture_output=True, check=True)
targets = []
in_inputs = False
for line in proc.stdout.splitlines():
    if line.strip() == "inputs:":
        in_inputs = True
        continue
    if line.strip() == "outputs:":
        break
    if in_inputs:
        t = line.strip()
        if t and not t.startswith("|"):
            targets.append(t.lstrip("| ").strip())
        elif t.startswith("| "):
            targets.append(t[2:].strip())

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
all_targets = list(dict.fromkeys([*targets, *extra_runtime]))
pathlib.Path(out_file).write_text("\n".join(all_targets) + "\n", encoding="utf-8")
print(f"Prepared {len(all_targets)} pre-link targets for ninja")
PY

set +e
timeout -k 3m -s INT "${TIMEOUT_SEC}s" \
  xargs -a "$TARGETS_FILE" "$NINJA" -C "${SRC_DIR}/${OUT_DIR}" -j 4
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

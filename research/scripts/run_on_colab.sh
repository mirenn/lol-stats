#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COLAB_BIN="${COLAB_BIN:-$HOME/.local/bin/colab}"

GPU="T4"
PRESET="colab_pro"
N_ENVS="8"
OUT_DIR="$REPO_ROOT/research/outputs/colab_cli"
MOUNT_DRIVE="0"
EXTRA_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --gpu)
      GPU="$2"
      shift 2
      ;;
    --preset)
      PRESET="$2"
      shift 2
      ;;
    --n-envs)
      N_ENVS="$2"
      shift 2
      ;;
    --out-dir)
      OUT_DIR="$2"
      shift 2
      ;;
    --mount-drive)
      MOUNT_DRIVE="1"
      shift
      ;;
    --)
      shift
      EXTRA_ARGS+=("$@")
      break
      ;;
    *)
      EXTRA_ARGS+=("$1")
      shift
      ;;
  esac
done

if [[ ! -x "$COLAB_BIN" ]]; then
  echo "Error: colab wrapper not found at $COLAB_BIN" >&2
  exit 1
fi

export PYTHON_KEYRING_BACKEND="${PYTHON_KEYRING_BACKEND:-keyrings.alt.file.PlaintextKeyring}"

echo "[1/7] Checking Google Colab CLI authentication..."
if ! "$COLAB_BIN" usage </dev/null; then
  echo "" >&2
  echo "Not authenticated with Google Colab CLI yet." >&2
  echo "Run one-time login via:" >&2
  echo "  ~/.local/bin/colab-auth-helper.py url" >&2
  echo "  ~/.local/bin/colab-auth-helper.py exchange <AUTH_CODE>" >&2
  exit 1
fi

SESSION="lol_rl_$(date +%Y%m%d_%H%M%S)"
TAR_PATH="/tmp/${SESSION}_src.tar.gz"
SESSION_CREATED="0"

cleanup() {
  local rc=$?
  if [[ "$SESSION_CREATED" == "1" ]]; then
    echo "[cleanup] Stopping Colab session $SESSION..."
    "$COLAB_BIN" stop -s "$SESSION" >/dev/null 2>&1 || true
  fi
  rm -f "$TAR_PATH"
  exit "$rc"
}
trap cleanup EXIT INT TERM

mkdir -p "$OUT_DIR"

echo "[2/7] Packaging local source tarball..."
TAR_PATHS=("research/run_quick_rl.py" "research/toplane_sim" "collector/src")
if [[ -f "$REPO_ROOT/collector/data/matchups/matchup_calibration.json" ]]; then
  TAR_PATHS+=("collector/data/matchups/matchup_calibration.json")
fi
tar -C "$REPO_ROOT" --exclude="__pycache__" --exclude="*.pyc" -czf "$TAR_PATH" "${TAR_PATHS[@]}"

echo "[3/7] Provisioning Colab runtime (session=$SESSION, gpu=$GPU)..."
if [[ "$GPU" == "none" ]]; then
  "$COLAB_BIN" new -s "$SESSION" --high-mem || "$COLAB_BIN" new -s "$SESSION"
elif [[ "$GPU" == "T4" || "$GPU" == "A100" ]]; then
  "$COLAB_BIN" new -s "$SESSION" --gpu "$GPU" --high-mem || "$COLAB_BIN" new -s "$SESSION" --gpu "$GPU"
else
  "$COLAB_BIN" new -s "$SESSION" --gpu "$GPU"
fi
SESSION_CREATED="1"
"$COLAB_BIN" status -s "$SESSION"

if [[ "$MOUNT_DRIVE" == "1" ]]; then
  echo "[optional] Mounting Google Drive on VM..."
  "$COLAB_BIN" drivemount -s "$SESSION"
fi

echo "[4/7] Installing RL packages on Colab VM..."
"$COLAB_BIN" install -s "$SESSION" gymnasium "stable-baselines3[extra]" sb3-contrib httpx

echo "[5/7] Uploading source tarball to /content/lol_stats_src.tar.gz..."
"$COLAB_BIN" upload -s "$SESSION" "$TAR_PATH" /content/lol_stats_src.tar.gz

echo "[6/7] Running remote training (preset=$PRESET, n_envs=$N_ENVS)..."
EXTRA_ARGS_JSON="$(python3 -c 'import json, sys; print(json.dumps(sys.argv[1:]))' ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"})"

"$COLAB_BIN" exec -s "$SESSION" <<EOF
import inspect
import json
import pathlib
import shutil
import subprocess
import sys
import tarfile

root = pathlib.Path("/content/lol-stats")
out_dir = pathlib.Path("/content/rl_out")
if root.exists():
    shutil.rmtree(root)
root.mkdir(parents=True, exist_ok=True)
out_dir.mkdir(parents=True, exist_ok=True)

with tarfile.open("/content/lol_stats_src.tar.gz", "r:gz") as tf:
    if "filter" in inspect.signature(tf.extractall).parameters:
        tf.extractall(root, filter="data")
    else:
        tf.extractall(root)

extra_args = json.loads(${EXTRA_ARGS_JSON@Q})
cmd = [
    sys.executable,
    "-u",
    str(root / "research" / "run_quick_rl.py"),
    "--preset", ${PRESET@Q},
    "--n-envs", ${N_ENVS@Q},
    "--subproc",
    "--output-dir", str(out_dir),
    *extra_args,
]
print("Executing:", " ".join(cmd), flush=True)
proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
assert proc.stdout is not None
for line in proc.stdout:
    print(line, end="", flush=True)
rc = proc.wait()
if rc != 0:
    raise RuntimeError(f"Training failed with exit code {rc}")

if ${MOUNT_DRIVE@Q} == "1":
    drive_out = pathlib.Path("/content/drive/MyDrive/lol_stats_matchup_lab/rl_outputs")
    if drive_out.parent.exists():
        drive_out.mkdir(parents=True, exist_ok=True)
        for p in out_dir.iterdir():
            if p.is_file():
                shutil.copy2(p, drive_out / p.name)
        print(f"Mirrored outputs to Google Drive: {drive_out}", flush=True)

files = sorted(p.name for p in out_dir.iterdir() if p.is_file() and p.name != "manifest.txt")
(out_dir / "manifest.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
print("Generated files:", files, flush=True)
EOF

echo "[7/7] Downloading artifacts to $OUT_DIR..."
"$COLAB_BIN" download -s "$SESSION" /content/rl_out/manifest.txt "$OUT_DIR/manifest.txt"
while IFS= read -r fname; do
  [[ -z "$fname" ]] && continue
  echo "  downloading $fname..."
  "$COLAB_BIN" download -s "$SESSION" "/content/rl_out/$fname" "$OUT_DIR/$fname"
done < "$OUT_DIR/manifest.txt"

echo "[usage] Current Colab quota summary:"
"$COLAB_BIN" usage || true
echo "Done. Results saved to $OUT_DIR"

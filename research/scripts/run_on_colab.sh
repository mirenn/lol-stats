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
RESUME_BLUE_MODEL=""
RESUME_RED_DIR=""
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
    --resume-blue-model)
      RESUME_BLUE_MODEL="$2"
      shift 2
      ;;
    --resume-red-dir)
      RESUME_RED_DIR="$2"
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

retry_cmd() {
  local max_attempts="$1"
  local hard_timeout="$2"
  shift 2
  local attempt=1
  while true; do
    if timeout -k 5 "$hard_timeout" "$@"; then
      return 0
    fi
    local rc=$?
    if (( attempt >= max_attempts )); then
      echo "Command failed after $attempt attempts (rc=$rc): $*" >&2
      return "$rc"
    fi
    echo "[retry] Attempt $attempt/$max_attempts failed (rc=$rc); retrying in 4s..." >&2
    attempt=$((attempt + 1))
    sleep 4
  done
}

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
CKPT_STAGE="/tmp/${SESSION}_ckpts"
CKPT_TAR="/tmp/${SESSION}_ckpts.tar.gz"
SESSION_CREATED="0"

cleanup() {
  local rc=$?
  if [[ "$SESSION_CREATED" == "1" ]]; then
    echo "[cleanup] Stopping Colab session $SESSION..."
    "$COLAB_BIN" stop -s "$SESSION" >/dev/null 2>&1 || true
  fi
  rm -rf "$TAR_PATH" "$CKPT_STAGE" "$CKPT_TAR"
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
sleep 2
retry_cmd 3 30 "$COLAB_BIN" status -s "$SESSION"

if [[ "$MOUNT_DRIVE" == "1" ]]; then
  echo "[optional] Mounting Google Drive on VM..."
  retry_cmd 3 120 "$COLAB_BIN" drivemount -s "$SESSION"
fi

echo "[4/7] Installing RL packages on Colab VM..."
retry_cmd 3 180 "$COLAB_BIN" install -s "$SESSION" gymnasium stable-baselines3 sb3-contrib httpx

echo "[5/7] Uploading source tarball to /content/lol_stats_src.tar.gz..."
retry_cmd 3 120 "$COLAB_BIN" upload -s "$SESSION" "$TAR_PATH" /content/lol_stats_src.tar.gz

if [[ -n "$RESUME_BLUE_MODEL" || -n "$RESUME_RED_DIR" ]]; then
  echo "[5b/7] Packaging & uploading resume checkpoints..."
  rm -rf "$CKPT_STAGE"
  mkdir -p "$CKPT_STAGE"
  if [[ -n "$RESUME_BLUE_MODEL" ]]; then
    if [[ ! -f "$RESUME_BLUE_MODEL" ]]; then
      echo "Error: --resume-blue-model not found: $RESUME_BLUE_MODEL" >&2
      exit 1
    fi
    cp "$RESUME_BLUE_MODEL" "$CKPT_STAGE/blue_model.zip"
    EXTRA_ARGS+=("--resume-blue-model" "/content/resume_ckpts/blue_model.zip")
  fi
  if [[ -n "$RESUME_RED_DIR" ]]; then
    if [[ ! -d "$RESUME_RED_DIR" ]]; then
      echo "Error: --resume-red-dir not found: $RESUME_RED_DIR" >&2
      exit 1
    fi
    mkdir -p "$CKPT_STAGE/red"
    shopt -s nullglob
    red_zips=("$RESUME_RED_DIR"/*_model.zip)
    shopt -u nullglob
    if (( ${#red_zips[@]} > 0 )); then
      cp "${red_zips[@]}" "$CKPT_STAGE/red/"
    fi
    EXTRA_ARGS+=("--resume-red-dir" "/content/resume_ckpts/red")
  fi
  tar -C "$CKPT_STAGE" -czf "$CKPT_TAR" .
  retry_cmd 3 180 "$COLAB_BIN" upload -s "$SESSION" "$CKPT_TAR" /content/resume_ckpts.tar.gz
fi

echo "[6/7] Launching detached remote training (preset=$PRESET, n_envs=$N_ENVS)..."
CFG_B64="$(python3 -c 'import base64, json, sys; print(base64.b64encode(json.dumps({"preset": sys.argv[1], "n_envs": sys.argv[2], "mount_drive": sys.argv[3], "extra_args": sys.argv[4:]}).encode("utf-8")).decode("ascii"))' "$PRESET" "$N_ENVS" "$MOUNT_DRIVE" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"})"

LAUNCH_CODE=$(cat <<EOF
import base64
import json
import pathlib
import shutil
import subprocess
import sys

out_dir = pathlib.Path("/content/rl_out")
if out_dir.exists():
    shutil.rmtree(out_dir)
out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "job_cfg.json").write_bytes(base64.b64decode("$CFG_B64"))

job_script = """import inspect
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import traceback

root = pathlib.Path("/content/lol-stats")
out_dir = pathlib.Path("/content/rl_out")
exit_path = out_dir / "exit_code.txt"
cfg = json.loads((out_dir / "job_cfg.json").read_text(encoding="utf-8"))
rc = 1
try:
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open("/content/lol_stats_src.tar.gz", "r:gz") as tf:
        if "filter" in inspect.signature(tf.extractall).parameters:
            tf.extractall(root, filter="data")
        else:
            tf.extractall(root)

    ckpt_tar = pathlib.Path("/content/resume_ckpts.tar.gz")
    ckpt_dir = pathlib.Path("/content/resume_ckpts")
    if ckpt_tar.is_file():
        if ckpt_dir.exists():
            shutil.rmtree(ckpt_dir)
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(ckpt_tar, "r:gz") as tf:
            if "filter" in inspect.signature(tf.extractall).parameters:
                tf.extractall(ckpt_dir, filter="data")
            else:
                tf.extractall(ckpt_dir)

    cmd = [
        sys.executable,
        "-u",
        str(root / "research" / "run_quick_rl.py"),
        "--preset", str(cfg["preset"]),
        "--n-envs", str(cfg["n_envs"]),
        "--subproc",
        "--output-dir", str(out_dir),
        *cfg["extra_args"],
    ]
    print("Executing:", " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line, end="", flush=True)
    rc = int(proc.wait())
    if rc == 0:
        if cfg["mount_drive"] == "1":
            drive_out = pathlib.Path("/content/drive/MyDrive/lol_stats_matchup_lab/rl_outputs")
            if drive_out.parent.exists():
                drive_out.mkdir(parents=True, exist_ok=True)
                for p in out_dir.iterdir():
                    if p.is_file() and p.name not in ("train.log", "job.pid", "exit_code.txt", "job_cfg.json"):
                        shutil.copy2(p, drive_out / p.name)
                print(f"Mirrored outputs to Google Drive: {drive_out}", flush=True)
        files = sorted(
            p.name
            for p in out_dir.iterdir()
            if p.is_file() and p.name not in ("manifest.txt", "train.log", "job.pid", "exit_code.txt", "job_cfg.json")
        )
        (out_dir / "manifest.txt").write_text(chr(10).join(files) + chr(10), encoding="utf-8")
        print("Generated files:", files, flush=True)
except Exception:
    traceback.print_exc()
    rc = 1
finally:
    tmp_exit = out_dir / "exit_code.txt.tmp"
    tmp_exit.write_text(str(rc), encoding="utf-8")
    os.replace(tmp_exit, exit_path)
"""

run_job_path = pathlib.Path("/content/run_job.py")
run_job_path.write_text(job_script, encoding="utf-8")

log_fh = open(out_dir / "train.log", "w", encoding="utf-8")
proc = subprocess.Popen(
    [sys.executable, "-u", str(run_job_path)],
    stdout=log_fh,
    stderr=subprocess.STDOUT,
    start_new_session=True,
    close_fds=True,
)
(out_dir / "job.pid").write_text(str(proc.pid), encoding="utf-8")
print(f"Detached job started (pid={proc.pid}).", flush=True)
EOF
)

retry_cmd 3 75 bash -c 'exec "$1" exec -s "$2" --timeout 60 <<< "$3"' _ "$COLAB_BIN" "$SESSION" "$LAUNCH_CODE"

OFFSET=0
CONSEC_FAILS=0
DEAD_NO_EXIT=0

while true; do
  sleep 15
  POLL_CODE=$(cat <<EOF
import json
import os
import pathlib

out_dir = pathlib.Path("/content/rl_out")
log_path = out_dir / "train.log"
exit_path = out_dir / "exit_code.txt"
pid_path = out_dir / "job.pid"

offset = int(${OFFSET})
chunk = ""
new_offset = offset
if log_path.is_file():
    size = log_path.stat().st_size
    if size > offset:
        with open(log_path, "rb") as f:
            f.seek(offset)
            raw = f.read(size - offset)
        new_offset = offset + len(raw)
        chunk = raw.decode("utf-8", errors="replace")

exit_code = None
if exit_path.is_file():
    txt = exit_path.read_text(encoding="utf-8").strip()
    if txt:
        exit_code = int(txt)

alive = False
if pid_path.is_file():
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
        os.kill(pid, 0)
        alive = True
    except (OSError, ValueError):
        alive = False

print("__POLL_JSON__:" + json.dumps({"offset": new_offset, "chunk": chunk, "exit_code": exit_code, "alive": alive}))
EOF
)

  set +e
  POLL_OUT="$(timeout -k 5 45 "$COLAB_BIN" exec -s "$SESSION" --timeout 30 <<< "$POLL_CODE" 2>&1)"
  POLL_RC=$?
  set -e

  if [[ "$POLL_RC" -ne 0 ]] || ! grep -q "__POLL_JSON__:" <<< "$POLL_OUT"; then
    CONSEC_FAILS=$((CONSEC_FAILS + 1))
    echo "[poll] transient disconnect or empty poll (${CONSEC_FAILS}/8, rc=$POLL_RC); reconnecting in 5s..." >&2
    if (( CONSEC_FAILS >= 8 )); then
      echo "[poll] Too many consecutive poll failures. Last output:" >&2
      echo "$POLL_OUT" >&2
      exit 1
    fi
    sleep 5
    continue
  fi

  CONSEC_FAILS=0
  PARSED="$(python3 -c '
import json, sys
for line in sys.stdin:
    if line.startswith("__POLL_JSON__:"):
        d = json.loads(line[len("__POLL_JSON__:"):])
        print(d["offset"])
        print("" if d["exit_code"] is None else d["exit_code"])
        print("1" if d["alive"] else "0")
        sys.stdout.write(d["chunk"])
        break
' <<< "$POLL_OUT")"

  NEW_OFFSET="$(sed -n '1p' <<< "$PARSED")"
  EXIT_CODE="$(sed -n '2p' <<< "$PARSED")"
  ALIVE="$(sed -n '3p' <<< "$PARSED")"
  CHUNK="$(sed -n '4,$p' <<< "$PARSED")"

  if [[ -n "$NEW_OFFSET" ]]; then
    OFFSET="$NEW_OFFSET"
  fi
  if [[ -n "$CHUNK" ]]; then
    printf "%s\n" "$CHUNK"
  fi

  if [[ -n "$EXIT_CODE" ]]; then
    if [[ "$EXIT_CODE" == "0" ]]; then
      echo "[6/7] Remote training finished cleanly (exit_code=0)."
      break
    else
      echo "[6/7] Remote training failed (exit_code=$EXIT_CODE)." >&2
      exit "$EXIT_CODE"
    fi
  fi

  if [[ "$ALIVE" == "0" ]]; then
    DEAD_NO_EXIT=$((DEAD_NO_EXIT + 1))
    if (( DEAD_NO_EXIT >= 2 )); then
      echo "[6/7] Detached job exited without writing exit_code.txt." >&2
      exit 1
    fi
  else
    DEAD_NO_EXIT=0
  fi
done

echo "[7/7] Downloading artifacts to $OUT_DIR..."
retry_cmd 3 60 "$COLAB_BIN" download -s "$SESSION" /content/rl_out/manifest.txt "$OUT_DIR/manifest.txt"
while IFS= read -r fname; do
  [[ -z "$fname" ]] && continue
  echo "  downloading $fname..."
  retry_cmd 3 120 "$COLAB_BIN" download -s "$SESSION" "/content/rl_out/$fname" "$OUT_DIR/$fname"
done < "$OUT_DIR/manifest.txt"
if retry_cmd 2 60 "$COLAB_BIN" download -s "$SESSION" /content/rl_out/train.log "$OUT_DIR/train.log" >/dev/null 2>&1; then
  echo "  downloaded train.log"
fi

python3 - "$OUT_DIR" <<'PYUNWRAP'
import json
import pathlib
import sys

out_dir = pathlib.Path(sys.argv[1])
for md_path in out_dir.glob("*.md"):
    raw = md_path.read_text(encoding="utf-8", errors="replace").lstrip()
    if raw.startswith("{"):
        try:
            doc = json.loads(raw)
            if isinstance(doc, dict) and "cells" in doc and doc["cells"]:
                src = doc["cells"][0].get("source", "")
                if isinstance(src, list):
                    src = "".join(src)
                if src:
                    md_path.write_text(src, encoding="utf-8")
                    print(f"  unwrapped Jupyter JSON -> {md_path.name}")
        except Exception:
            pass
PYUNWRAP

echo "[usage] Current Colab quota summary:"
"$COLAB_BIN" usage || true
echo "Done. Results saved to $OUT_DIR"

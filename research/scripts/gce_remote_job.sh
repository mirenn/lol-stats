#!/usr/bin/env bash
set -euo pipefail

WORK_DIR="$HOME/lol_rl_work"
SRC_DIR="$WORK_DIR/lol-stats"
OUT_DIR="$WORK_DIR/rl_out"
CKPT_DIR="$WORK_DIR/resume_ckpts"
VENV_DIR="$WORK_DIR/.venv"

mkdir -p "$WORK_DIR" "$OUT_DIR"

echo "=== [VM] Host & CPU Info ==="
echo "Hostname : $(hostname)"
echo "vCPUs    : $(nproc)"
echo "Memory   : $(free -h | awk '/^Mem:/ {print $2}')"

echo "=== [VM] Extracting source archive ==="
rm -rf "$SRC_DIR"
mkdir -p "$SRC_DIR"
tar -xzf "$WORK_DIR/lol_stats_src.tar.gz" -C "$SRC_DIR"

if [[ -f "$WORK_DIR/resume_ckpts.tar.gz" ]]; then
  echo "=== [VM] Extracting resume checkpoints ==="
  rm -rf "$CKPT_DIR"
  mkdir -p "$CKPT_DIR"
  tar -xzf "$WORK_DIR/resume_ckpts.tar.gz" -C "$CKPT_DIR"
fi

echo "=== [VM] Installing uv & Python RL dependencies (CPU-only PyTorch) ==="
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

if [[ ! -d "$VENV_DIR" ]]; then
  uv venv "$VENV_DIR" --python 3.12 >/dev/null 2>&1 || uv venv "$VENV_DIR"
fi

uv pip install --python "$VENV_DIR/bin/python" --quiet \
  --index-url https://download.pytorch.org/whl/cpu \
  --extra-index-url https://pypi.org/simple \
  --index-strategy unsafe-best-match \
  torch numpy pandas matplotlib gymnasium stable-baselines3 sb3-contrib httpx

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONUNBUFFERED=1

echo "=== [VM] Starting RL training ==="
START_TS="$(date +%s)"
set +e
"$VENV_DIR/bin/python" -u "$SRC_DIR/research/run_quick_rl.py" \
  --subproc \
  --output-dir "$OUT_DIR" \
  "$@" 2>&1 | tee "$OUT_DIR/train.log"
TRAIN_RC="${PIPESTATUS[0]}"
set -e
END_TS="$(date +%s)"
ELAPSED=$((END_TS - START_TS))
echo "=== [VM] Training finished (rc=$TRAIN_RC, train_sec=${ELAPSED}s) ==="

echo "=== [VM] Archiving outputs ==="
tar -czf "$WORK_DIR/rl_out.tar.gz" -C "$OUT_DIR" .

exit "$TRAIN_RC"

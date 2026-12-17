#!/bin/sh
# Download one model (and its draft), pilot it, then go on to the next. Safe to re-run.
cd "$(dirname "$0")/.." || exit 1
step() { id=$1; shift
  uv run python scripts/download_models.py "$@"; code=$?
  if [ $code -eq 2 ]; then echo "DISK LIMIT: stopping downloads"; exit 2; fi
  if [ $code -ne 0 ]; then echo "DOWNLOAD FAILED $id"; return; fi
  ./bench run "$id" --pilot; echo "PILOT DONE $id exit=$?"
}
step gemma4-26b-4bit z-lab/gemma-4-26B-A4B-it-DFlash lmstudio-community/gemma-4-26B-A4B-it-MLX-4bit
step qwen3.5-9b-4bit z-lab/Qwen3.5-9B-DFlash mlx-community/Qwen3.5-9B-MLX-4bit
step glm-4.7-flash-4bit lmstudio-community/GLM-4.7-Flash-MLX-4bit
step inkling2-mini-4bit incoai/Inkling-2-Mini-DFlash2 lmstudio-community/Inkling-2-Mini-MLX-4bit
step flint-q4km incoai/Flint-DFlash2 lmstudio-community/flint-v1.1-GGUF:flint-v1.1-Q4_K_M.gguf
step muse-glimmer-30b-4bit incoai/Muse-Glimmer-30B-DFlash2 mlx-community/Muse-Glimmer-30B-4bit
echo ALL DONE

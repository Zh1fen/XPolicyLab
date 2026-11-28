#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
workspace="$(cd "${script_dir}/../../.." && pwd)"
robotwin_root="${ROBOTWIN_ROOT:-${workspace}/sim/RoboTwin}"
case "${1:-}" in
  -h|--help)
    echo "用法：$0 --check | --render"
    echo "      $0 --eval --task_name adjust_bottle --policy_name <模型> --port <服务端口> [RoboTwin 参数...]"
    echo "ROBOTWIN_ROOT 指定 RoboTwin 源码，ROBOTWIN_GPU_ID 指定仿真 GPU（默认 0）。"
    exit 0 ;;
esac

[[ -d "${robotwin_root}" ]] || { echo "找不到 RoboTwin 源码：${robotwin_root}" >&2; exit 1; }
cd "${robotwin_root}"
robotwin_python="${ROBOTWIN_PYTHON:-${PWD}/.venv/bin/python}"
[[ -x "${robotwin_python}" ]] || { echo "找不到 RoboTwin Python：${robotwin_python}" >&2; exit 1; }
export ROBOTWIN_GPU_ID="${ROBOTWIN_GPU_ID:-0}"
export PATH="${PWD}/.venv/bin:${PATH}"
export PYTHONUNBUFFERED=1
export PYTHONPATH="${PWD}${PYTHONPATH:+:${PYTHONPATH}}"
if [[ -x "${PWD}/.runtime/cuda/bin/nvcc" ]]; then
  export CUDA_HOME="${PWD}/.runtime/cuda"
  export PATH="${CUDA_HOME}/bin:${PATH}"
fi
mode="${1:---check}"
if [[ $# -gt 0 ]]; then shift; fi
case "${mode}" in
  --check|--render|--eval) exec "${robotwin_python}" "${script_dir}/robotwin_runtime.py" "${mode#--}" "$@" ;;
  *) echo "未知模式：${mode}，请看 --help" >&2; exit 2 ;;
esac

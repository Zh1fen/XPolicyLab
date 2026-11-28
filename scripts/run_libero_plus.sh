#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
WORKSPACE_ROOT="$(cd "${REPO_ROOT}/../.." && pwd)"
PLUS_ROOT="${LIBERO_PLUS_ROOT:-${WORKSPACE_ROOT}/sim/LIBERO-plus}"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "用法：$0 --check | --check-assets"
  echo "      PI05_CHECKPOINT_STEP=29999 $0 [suite] [client flags...]"
  echo "默认 libero_spatial，每任务 1 次；连接已启动的 OpenPI 服务。"
  echo "可设置 LIBERO_PLUS_ROOT、LIBERO_PLUS_PYTHON、LIBERO_CLIENT_ROOT、POLICY_HOST、POLICY_PORT、"
  echo "EVAL_GPU_ID、EVAL_SEED、EVAL_RESULT_ROOT。结果默认保存到独立时间戳目录。"
  exit 0
fi

[[ -d "${PLUS_ROOT}" ]] || { echo "找不到 LIBERO-Plus 源码：${PLUS_ROOT}" >&2; exit 1; }
PLUS_ROOT="$(cd "${PLUS_ROOT}" && pwd)"
PYTHON="${LIBERO_PLUS_PYTHON:-${PLUS_ROOT}/.venv/bin/python}"
[[ -x "${PYTHON}" ]] || { echo "找不到 LIBERO-Plus 解释器：${PYTHON}" >&2; exit 1; }
export LIBERO_CONFIG_PATH="${PLUS_ROOT}/.libero"
export MUJOCO_GL="${MUJOCO_GL:-egl}"
export MUJOCO_EGL_DEVICE_ID="${EVAL_GPU_ID:-0}"

# 本机无 root 安装的 ImageMagick；其他机器已有系统库时可省略此目录。
if [[ -d "${PLUS_ROOT}/.runtime/usr/lib/x86_64-linux-gnu" ]]; then
  export MAGICK_HOME="${PLUS_ROOT}/.runtime/usr"
  export LD_LIBRARY_PATH="${MAGICK_HOME}/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
  export MAGICK_CONFIGURE_PATH="${PLUS_ROOT}/.runtime/etc/ImageMagick-6"
  export MAGICK_CODER_MODULE_PATH="${MAGICK_HOME}/lib/x86_64-linux-gnu/ImageMagick-6.9.12/modules-Q16/coders"
fi

if [[ "${1:-}" == "--check" || "${1:-}" == "--check-assets" ]]; then
  MODE="$1"; shift
  exec "${PYTHON}" "${SCRIPT_DIR}/check_libero_plus.py" "${PLUS_ROOT}" "${MODE}" "$@"
fi

"${PYTHON}" "${SCRIPT_DIR}/check_libero_plus.py" "${PLUS_ROOT}" --check-assets
SUITE="${1:-libero_spatial}"
if [[ $# -gt 0 ]]; then shift; fi
export LIBERO_CLIENT_ROOT="${LIBERO_CLIENT_ROOT:-${WORKSPACE_ROOT}/sim/libero}"
LIBERO_CLIENT_ROOT="$(cd "${LIBERO_CLIENT_ROOT}" && pwd)"
export LIBERO_PLUS_CLIENT="${LIBERO_CLIENT_ROOT}/main.py"
export LIBERO_CLIENT_ENTRY="${SCRIPT_DIR}/libero_plus_client.py"
export LIBERO_PYTHON="${PYTHON}"
export EVAL_RESULT_ROOT="${EVAL_RESULT_ROOT:-${REPO_ROOT}/artifacts/libero-plus/$(date +%Y%m%d-%H%M%S)-$$}"
exec bash "${REPO_ROOT}/policy/Pi_05/eval_libero.sh" "${SUITE}" 1 "$@"

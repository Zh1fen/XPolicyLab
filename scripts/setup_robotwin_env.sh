#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
workspace="$(cd "${script_dir}/../../.." && pwd)"
default_root="${workspace}/sim/RoboTwin"
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "用法：$0 [RoboTwin 源码目录]"
  echo "需要 uv、CUDA 12.1 工具链及兼容 C++ 编译器，支持 CUDA_HOME、CC 和 CXX。"
  echo "此脚本安装仿真依赖，不下载数字资产。"
  exit 0
fi

cd "${1:-${ROBOTWIN_ROOT:-${default_root}}}"
root="${PWD}"
[[ -f scripts/requirements.txt && -f scripts/eval_policy_xpolicylab.py ]] || {
  echo "不是 RoboTwin 源码目录：${root}" >&2; exit 1;
}
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.10 .venv
fi
python="${root}/.venv/bin/python"
local_toolchain="${root}/.runtime/toolchain/usr"
if [[ -x "${local_toolchain}/bin/g++-12" ]]; then
  export CC="${CC:-${local_toolchain}/bin/gcc-12}"
  export CXX="${CXX:-${local_toolchain}/bin/g++-12}"
  export LD_LIBRARY_PATH="${local_toolchain}/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
fi
if [[ -x "${root}/.runtime/cuda/bin/nvcc" ]]; then
  export CUDA_HOME="${CUDA_HOME:-${root}/.runtime/cuda}"
fi
if [[ -n "${CUDA_HOME:-}" ]]; then
  export PATH="${CUDA_HOME}/bin:${PATH}"
fi
export PATH="${root}/.venv/bin:${PATH}"

echo "安装 RoboTwin Python 依赖：${python}"
uv pip install --python "${python}" -r scripts/requirements.txt 'torchvision==0.19.1' 'zarr<3' \
  'setuptools==69.5.1' setuptools-scm wheel ninja imageio-ffmpeg
"${python}" - <<'PY'
from pathlib import Path
import sys
import imageio_ffmpeg
path = Path(sys.prefix) / 'bin/ffmpeg'
if not path.exists() and not path.is_symlink():
    path.symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
PY

"${python}" - <<'PY'
from importlib.util import find_spec
from pathlib import Path
edits = [
    ("sapien", "wrapper/urdf_loader.py", 'open(urdf_file, "r")', 'open(urdf_file, "r", encoding="utf-8")'),
    ("mplib", "planner.py", " < 1e-4 or collide or not within_joint_limit", " < 1e-4 or not within_joint_limit"),
]
for package, name, before, after in edits:
    path = Path(find_spec(package).origin).parent / name
    original = path.read_text()
    if before in original:
        # Replace through a new inode because uv's cache may hardlink packages.
        patched = path.with_suffix(".robolab-tmp")
        patched.write_text(original.replace(before, after))
        patched.replace(path)
    elif after not in original:
        raise RuntimeError("兼容补丁无法匹配：" + str(path))
PY

command -v nvcc >/dev/null || { echo "CuRobo 安装需要 CUDA 12.1 nvcc，请设置 CUDA_HOME" >&2; exit 1; }
if [[ ! -f envs/curobo/setup.py ]]; then
  git clone --branch v0.7.8 --depth 1 https://github.com/NVlabs/curobo.git envs/curobo
fi
echo "编译 CuRobo v0.7.8"
export MAX_JOBS="${MAX_JOBS:-2}"
uv pip install --python "${python}" --no-build-isolation -e envs/curobo 'warp-lang==1.12.0' \
  'numpy==1.26.4' 'torch==2.4.1'
echo "安装结束，运行 ${script_dir}/run_robotwin.sh --check 和 --render 验证"

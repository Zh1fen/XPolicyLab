#!/usr/bin/env bash
# Set up the LingBot-VLA 1.0 inference environment used by RoboTwin.
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
    echo "用法：bash scripts/setup_lingbot_vla_robotwin.sh"
    echo "使用 uv 安装 Python 3.12 推理环境到 policy/LingBot_VLA/.venv。"
    exit 0
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
adapter="${repo}/policy/LingBot_VLA"
venv="${adapter}/.venv"
lerobot="${venv}/src/lerobot"
revision="0cf864870cf29f4738d3ade893e6fd13fbd7cdb5"

if [[ ! -x "${venv}/bin/python" ]]; then
    uv venv --allow-existing --python 3.12 "${venv}"
fi
if [[ ! -d "${lerobot}/.git" ]]; then
    mkdir -p "${lerobot}"
    git -C "${lerobot}" init -q
fi
if ! git -C "${lerobot}" cat-file -e "${revision}^{commit}" 2>/dev/null; then
    git -C "${lerobot}" fetch --depth 1 https://github.com/huggingface/lerobot.git "${revision}"
fi
git -C "${lerobot}" checkout --detach "${revision}"

uv pip install --python "${venv}/bin/python" --torch-backend cu128 \
    'torch==2.8.0' 'torchvision==0.23.0' 'torchcodec==0.6.0' 'torchdata==0.11.0' \
    'transformers==4.51.3' 'diffusers==0.32.2' 'numpy==1.26.4' 'pandas==2.3.3' 'pyarrow==21.0.0' \
    'scipy==1.16.3' 'datasets==3.6.0' 'opencv-python-headless<4.12' \
    pyyaml h5py 'websockets>=14' msgpack msgpack-numpy 'pydantic>=2.5' \
    einops tqdm safetensors draccus pillow numpydantic wrapt jsonlines av deepdiff gymnasium \
    accelerate ipdb tensorboard imageio rich termcolor tyro blobfile

CUDA_VISIBLE_DEVICES="" PYTHONPATH="${repo}/..:${adapter}/lingbot_vla:${lerobot}" \
    "${venv}/bin/python" -c 'from XPolicyLab.policy.LingBot_VLA.model import Model; print("LingBot‑VLA 1.0 推理依赖检查通过")'

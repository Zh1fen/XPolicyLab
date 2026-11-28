# 2026-11-18：RoboTwin 2.0 独立仿真环境

- 在 `workspace/sim/RoboTwin` 克隆官方版本 `ea8b21121ebb3cd201ff5b3fe361944ac94eda3f`。uv 安装 Python 3.10.22 和独立虚拟环境，沿用官方 SAPIEN、MPlib、NumPy 和 PyTorch 版本。配对固定 torchvision 0.19.1，并限制 Zarr 主版本。
- 现有 NVIDIA 驱动和 Vulkan 已可渲染。缺少的 CUDA 12.1 编译器、运行时头文件和 CCCL 从 NVIDIA 官方包校验后解包到 `.runtime/cuda`，本机 GCC/G++ 12 从 Ubuntu 软件包解包到 `.runtime/toolchain`。本地 `nvcc`、G++ 与 sm_86 CUDA 核函数编译、链接和执行通过。
- `scripts/setup_robotwin_env.sh` 重建 Python/CuRobo 环境，按上游说明局部修正 SAPIEN 的 URDF 字符编码及 MPlib planner，并从 imageio-ffmpeg 安装独立环境用的 ffmpeg 命令。
- `./scripts/run_robotwin.sh --render` 在正式 `.venv` 验证 SAPIEN Vulkan 光追离屏渲染，得到非空 64×64×4 图像。还验证 PyTorch 2.4.1+cu121 的 CUDA 可见性和 MPlib、Open3D 等模块导入。
- `python3 scripts/download_robotwin_assets.py --dry-run` 可查看下载预算。固定三个资产包的 HF revision 和 SHA-256，`--clean` 先下约 3.96 GB 的机器人与物体。模拟 zip 验证校验、临时发布、重复跳过及拒绝越界路径。官方大包未下载。
- `scripts/run_robotwin.sh --eval` 可调用官方客户端，使用当前 RoboLab checkout 的标准 ws client。当前只有 LIBERO 的 Pi_05 checkpoint，RoboTwin 控制台模型兼容名单保持空。完整的任务初始化、轨迹与模型评测尚未运行。

使用命令与重建步骤见 [RoboTwin 手册](../reproduction/robotwin.md)。

CuRobo v0.7.8 以 `TORCH_CUDA_ARCH_LIST=8.6 MAX_JOBS=2 ./scripts/setup_robotwin_env.sh` 编译通过，产出 5 个 CUDA 扩展。
`./scripts/run_robotwin.sh --check` 验证官方内置 Franka 的 GPU 正运动学，另用 CuRobo MotionGen 规划了一个仿真的 1 cm 目标位移，
`plan.success` 为真。官方 RoboTwin 任务模块在导入时读取物体资产，缺资产时包装脚本给出明确提示。
正式 Python 包清单和安装日志分别位于 `.runtime/environment.freeze.txt`、`.runtime/setup.log`。
逐文件 `bash -n`、`python3 scripts/check_workspace.py` 和 `git diff --check` 通过。

## 2026-11-19 干净场景资产与模型版本核对

机器人和物体资产安装后，`ROBOTWIN_GPU_ID=1 ./scripts/run_robotwin.sh --check` 通过 CuRobo 运动学和官方 `adjust_bottle` 导入，仍提示缺少背景纹理。`./scripts/run_robotwin.sh --eval --help` 可进入官方评测参数解析。模型 rollout 待验证。

核对本机 RoboTwin commit 与上游 2.0 版本，确认 `LingBot_VLA` 为 1.0 适配。公开 RoboTwin 权重及接入要求见[手册](../reproduction/robotwin.md)和 [LingBot_VLA 适配器](../../policy/LingBot_VLA/README.md)。

新增 `scripts/download_robotwin_checkpoints.py`，固定两份推理权重的上游修订、文件大小与 SHA-256。
`--dry-run` 检查默认和指定模型路径。实际下载和校验三份上游小文件，验证两个大文件均返回正确的 HTTP 206 范围。
本地 HTTP 样例验证断点续传、校验后发布、重复运行与损坏拒绝。完整大权重由用户下载，模型加载待验证。

ModelScope 对 `lingbot-vla-4b-posttrain-robotwin` 返回 404，同一接口可列出 4B 基础模型文件。
下载脚本增加 `--hf-endpoint`。`huggingface.co` 和 `hf-mirror.com` 的 2 MiB 范围请求均返回 206，转至同一 CDN。
改为每次重试重新启动 curl，本地 HTTP 样例在下载到第 9 个字节时断开，下一次请求从该位置恢复并通过 SHA-256 校验。

## 2026-11-19 场景实测与 LingBot 预检查

- 在 RoboTwin 根目录以 `CUDA_VISIBLE_DEVICES=1 .venv/bin/python -` 调用上游 `load_task_args` 和 `adjust_bottle.setup_demo`，固定 seed 0。干净与随机场景均读取所需的三路 320×240 RGB、有限的 14 维关节状态，并用当前关节状态执行一步 `qpos` 控制。
- 下载并校验 Qwen2.5-VL-3B-Instruct revision `66285546d2b821cf421d4f5eb2576359d3770cd3` 的处理器配置及 tokenizer 文件，在现有 Transformers 环境离线加载并编码样例指令。LingBot checkpoint 的 safetensors 文件头可读。
- 本机尚无独立 LingBot 推理环境，公开 checkpoint 的 YAML 也缺少当前 adapter 直接读取的 `model.tokenizer_path`。GPU 均有任务运行，未执行模型推理与闭环评测。

## 2026-11-19 网页评测入口

- 安装独立 Python 3.12、PyTorch 2.8 CUDA 12.8、Transformers 4.51.3 的 LingBot 推理环境。`bash scripts/setup_lingbot_vla_robotwin.sh` 可重建并检查依赖。
- 接入官方 50 项任务、干净／随机场景以及独立模型与仿真 GPU。已验证两种场景全选、每任务 100 回合均生成 5,000 回合的执行计划。视频与日志进入控制台运行目录。
- 原生仿真客户端连接标准 WS 策略服务已实测。适配公开 checkpoint 的配置、BF16 和分位数反归一化后，真实 checkpoint 通过三路 RGB 单次推理，输出 50 个有限的 14 维关节动作。完整回合留待用户发起。
- `test_evaluation.py` 15 项、`test_web.py` 22 项、浏览器表单检查及工作区检查通过。

## 2026-11-19 仿真 GPU 与显存

- 运行 `2f550633b6ac48c6` 把策略和仿真都放在物理 GPU 0。首回合执行到 400 步，之后多个 seed 在首个动作前分配左腕相机缓冲区失败。观察时显存仅余 26 MiB，策略与仿真进程分别占 8,742 和 4,934 MiB。
- 策略和仿真按 NVIDIA UUID 分别绑定，SAPIEN 的旧 renderer 和场景渲染系统使用同一设备。顺序客户端在新场景前释放旧实例和缓存，保留上游回合计数。
- `ROBOTWIN_GPU_ID=1 ./scripts/run_robotwin.sh --render` 在物理 GPU 1 的 PCI `0000:38:00.0` 通过。`artifacts/qa-robotwin-gpu/repeat.py` 验证两次真实 `adjust_bottle` 初始化和相机采样，进程显存两次均为 4,971 MiB，中间降至 1,174 MiB。三轮探针达到 170 秒上限，长跑待验证。
- 浏览器检查默认分卡和手动修改环境 GPU。控制台空闲时重启并验证默认模型 GPU 0、环境 GPU 1，仍可选择全部 50 项。后端测试 15 项、网页测试 22 项及工作区检查通过。

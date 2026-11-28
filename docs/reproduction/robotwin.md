# RoboTwin 2.0 环境

本地源码位于工作区的 `sim/RoboTwin`，和 LIBERO 使用各自的 Python 环境。
[RoboTwin 官方安装说明](https://robotwin-platform.github.io/doc/usage/robotwin-install.html)列出了 Vulkan、CUDA、CuRobo 和数字资产的要求。

| 项目 | 本地设置 |
| --- | --- |
| RoboTwin 源码 | `sim/RoboTwin`，commit `ea8b21121ebb3cd201ff5b3fe361944ac94eda3f` |
| Python | `sim/RoboTwin/.venv/bin/python`，3.10.22 |
| 仿真 | SAPIEN 3.0.0b1、NumPy 1.26.4、MPlib 0.2.1 |
| CUDA 与运动规划 | PyTorch 2.4.1、CUDA 12.1、CuRobo v0.7.8（`d64c4b005459db10c5dd867d8b30a87d5bda9bdb`） |
| 编译器 | 本机 CUDA 12.1 redistributables 与 GCC/G++ 12 解包在 `.runtime/` |
| 资产版本 | `TianxingChen/RoboTwin2.0`，revision `3dc3b798668feb99ac61cc9086d84cbcc3d79186` |

## 下载资产

从 RoboLab 根目录运行。只准备通常用于初次检查的干净场景时，下载约 4 GB：

```bash
python3 scripts/download_robotwin_assets.py --clean
```

需要 `demo_randomized` 时再执行下面命令，已有机器人和物体会直接跳过，另下载约 11 GB 纹理：

```bash
python3 scripts/download_robotwin_assets.py
```

脚本提供断点续传、SHA-256 校验、临时目录解压和官方 embodiment 路径配置。
压缩包保存在 `sim/RoboTwin/.downloads/`，解压后需要额外磁盘空间。
`--dry-run` 可查看各包大小和目标路径。

2026-11-19 已确认本机的机器人、物体和背景纹理均已安装。`adjust_bottle` 在 `demo_clean` 与 `demo_randomized` 均完成场景初始化、三路 RGB 观测和一步关节控制。

## 下载评测权重

`python3 scripts/download_robotwin_checkpoints.py` 下载 Robbyant 的 LingBot-VLA 1.0 4B 和 Motus 的 Pi_05 RoboTwin 2.0 权重。
两份共约 24.26 GB，默认保存在仓库的 `checkpoints/robotwin/`，可用 `--output-dir` 指定位置。
使用 `--model lingbot-vla` 或 `--model pi05` 下载其中一份，`--dry-run` 查看来源和目录。
中断后重跑相同命令可续传，完整文件会经过 SHA-256 校验。
可用 `--hf-endpoint <HTTPS 地址>` 指定兼容镜像。切换地址会沿用同一修订和临时文件。
目前 ModelScope 上游链接的文件接口返回 404，RoboTwin 后训练权重使用 Hugging Face 下载源。

## 本机检查

```bash
./scripts/run_robotwin.sh --check
./scripts/run_robotwin.sh --render
```

`--check` 核对依赖、CUDA、CuRobo GPU 正运动学及资产状态。资产到齐后也检查官方任务导入。
`--render` 创建 64×64 的 Vulkan 光追测试场景。
测试场景无需数据、checkpoint 或窗口。实际任务还需要上述资产与运动规划。

## 使用已有的策略服务

以下入口调用 RoboTwin 的官方标准 ws 客户端。开启一个已有的兼容策略服务后，按实际模型和端口替换示例：

```bash
./scripts/run_robotwin.sh --eval --task_name adjust_bottle \
  --policy_name <策略名> --host 127.0.0.1 --port <端口> \
  --task_config demo_clean --test_num 1 --seed 0
```

资产准备好后，`--eval --help` 列出上游参数。手动短跑使用 `--test_num 1`，正式评测按所选场景与任务的协议执行。
桥接入口直接使用当前 RoboLab checkout 的标准 ws client，输出按官方规则保存在 `sim/RoboTwin/eval_result/`。
`ROBOTWIN_ROOT` 和 `ROBOTWIN_PYTHON` 可覆盖路径，`ROBOTWIN_GPU_ID` 设置仿真进程内 CUDA 可见 GPU。
选择能匹配机器配置、动作接口和训练数据的 checkpoint。

当前本地 Pi_05 权重用于 LIBERO。Motus 公开了 [在 RoboTwin 2.0 上微调的 PyTorch Pi_05 权重](https://huggingface.co/motus-robotics/pi0.5_robotwin2)。
接入该权重需要匹配训练使用的归一化数据、三路相机与双臂关节动作映射，目前尚未跑通。
LingBot 的版本和权重见 [LingBot_VLA 适配器](../../policy/LingBot_VLA/README.md)。
本机的 LingBot-VLA 1.0 RoboTwin checkpoint 已下载，`checkpoints/backbones/Qwen2.5-VL-3B-Instruct` 已准备并验证 tokenizer 与图像处理器。

## 从控制台发起评测

`./start.sh` 启动控制台。在 **RoboTwin 2.0** 中选择 LingBot-VLA 1.0、场景、任务和每任务回合数。
`全部已登记任务` 覆盖本机 RoboTwin 官方任务表的 50 项。`demo_clean` 与 `demo_randomized` 分别提交。
默认是 `adjust_bottle`、`demo_clean` 和 1 回合。完整评测按所用协议设置每任务预算。
每个任务的日志和视频写入本次控制台运行目录，模型服务在同一次运行内复用。
多卡时默认使用首张卡跑策略、第二张卡跑仿真，也可分别指定。在日志中按物理 GPU 编号与 PCI 地址核对，仿真进程内将该卡映射为 `cuda:0`。
控制台的顺序客户端在初始化下一场景前释放上一场景和渲染缓存。

重建策略端环境时运行 `bash scripts/setup_lingbot_vla_robotwin.sh`。
控制台从 `robotwin` 配置段读取源码、checkpoint 和 Python 路径，策略端使用 BF16 和 ALOHA AgileX 双臂关节控制。

## 重建环境

```bash
git clone https://github.com/RoboTwin-Platform/RoboTwin.git /path/to/RoboTwin
git -C /path/to/RoboTwin checkout ea8b21121ebb3cd201ff5b3fe361944ac94eda3f
CUDA_HOME=/path/to/cuda-12.1 ./scripts/setup_robotwin_env.sh /path/to/RoboTwin
```

安装脚本使用 uv 的独立虚拟环境。它应用官方安装流程的 SAPIEN / MPlib 兼容修改，
为 PyTorch 2.4.1 固定匹配的 torchvision 0.19.1，并编译 CuRobo。RGB 默认场景无需 PyTorch3D，点云任务需按官方说明另装。
本机运行库、安装日志与 Python 包版本清单记录在 `sim/RoboTwin/.runtime/`。
本机使用 NVIDIA [CUDA 12.1.1 redistributables](https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.1.1.json)
中的 `cuda_nvcc`、`cuda_cudart`、`cuda_cccl`，按所列 SHA-256 校验后解包。

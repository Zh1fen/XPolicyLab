# LIBERO-Plus：独立环境与资产下载

本机已完成独立环境和官方资产安装。依赖导入、图像处理、任务读取与资产目录检查已通过，
已用真实仿真验证初始化、渲染与步进，完整的 Pi_05 模型评测待跑。

## 已配置的环境

| 项目 | 路径 / 版本 |
| --- | --- |
| 官方源码 | `<workspace>/sim/LIBERO-plus`，commit `4976dc30028e805ff8094b55501d532c48fec182` |
| 独立 Python | `<workspace>/sim/LIBERO-plus/.venv/bin/python`，3.8.20 |
| 基础依赖 | 复制已有 `sim/libero/.venv`，修正 bin 脚本中的旧前缀；NumPy 1.22.4、SciPy 1.10.1、robosuite 1.4.1、MuJoCo 3.2.3 保持一致 |
| 扩展依赖 | Wand 0.6.13、scikit-image 0.21.0；新增 lazy-loader 0.4、networkx 3.1、PyWavelets 1.4.1、tifffile 2023.7.10 |
| 本地配置 | `<workspace>/sim/LIBERO-plus/.libero/config.yaml`；不使用原 `~/.libero/config.yaml` |
| ImageMagick | 6.9.12-98；运行库下载、解包在源码的 `.runtime/` 中，无需 sudo；启动脚本配置库、编码器和配置路径 |
| 版本记录 | `.libero/environment.freeze.txt`、`.libero/robolab-environment.json`，记录包版本、源码 commit、原生库包与客户端摘要 |

`<workspace>` 是 checkout 的上两级，本机为 `/home/zhanyifeng/workspace`。
LIBERO-Plus 和原 LIBERO 的模块名都叫 `libero`，必须独立使用。新的环境通过自己的
`libero-src.pth` 指向 Plus 源码；原环境、用户级配置和控制台 LIBERO 配置保持原状。

官方额外 Python 依赖为 `wand`、`scikit-image`；本机固定到兼容 Python 3.8 / NumPy 1.22 的版本。
系统已有 libexpat、fontconfig；缺少的 ImageMagick 及依赖使用 `apt download` 和 `dpkg-deb -x` 放入用户目录，
包括 imagemagick-6-common、libmagickcore-6.q16-7t64、libmagickwand-6.q16-7t64、libfftw3-double3、liblqr-1-0、libraw23t64。
Wand 查找库需要的 `.so` 链接也位于 `.runtime/usr/lib/` 中；没有更改系统链接或库缓存。

## 下载仿真资产

从 RoboLab 仓库根目录执行：

```bash
python3 scripts/download_libero_plus_assets.py
```

只下载官方 `Sylvest/LIBERO-plus` 的 `assets.zip`，不下载训练数据或模型权重。
脚本依赖系统 Python 3 和 curl；压缩包约 **6.4 GB（5.96 GiB）**，缓存到源码的 `.downloads/`。
支持断点续传，网络中断后重跑相同命令；SHA-256 通过后自动解压到 `libero/libero/assets/`。
官方压缩包的 `assets/` 前带有打包机器的长目录前缀，脚本自动识别唯一资产根目录并剥离前缀。
固定版本含 457,675 个条目，解压约 8.34 GiB。解压前核对磁盘余量并显示进度；完整性检查通过后才发布资产目录。
已安装相同版本时直接返回，不覆盖已有的其他资产目录；保留 zip 便于复用。

```bash
# 只查看路径和来源，不下载
python3 scripts/download_libero_plus_assets.py --dry-run

# 已自行下载官方压缩包时，直接校验、解压
python3 scripts/download_libero_plus_assets.py --archive /path/to/assets.zip

# 自定义源码或缓存位置
python3 scripts/download_libero_plus_assets.py --repo-root /path/to/LIBERO-plus --cache-dir /path/to/downloads
```

固定的 HF revision 为 `dd2bd61b7d9a6fef1abc52d606e983b41886a149`，资产 SHA-256 为
`96764a4bfbdaea98d4411598caeab235458318fe0f549611b93d1a323027b3cf`。
该值来自官方 Hugging Face 文件 LFS 元数据，避免上游替换文件后静默改变资产版本。

## 检查与原生评测入口

```bash
./scripts/run_libero_plus.sh --check
# 下载完成后再运行；缺资产时明确返回非零退出码
./scripts/run_libero_plus.sh --check-assets
```

检查实际包来源、Wand PNG 编码、scikit-image、高级环境类、OpenPI 客户端导入、任务 BDDL、首任务初始状态及资产目录。
`--check` 允许资产待下载；两个命令都不加载模型或创建仿真窗口。
可用 `LIBERO_PLUS_ROOT` / `LIBERO_PLUS_PYTHON` 覆盖默认源码和解释器。

模型服务仍按[原生服务手册](pi05-libero.md#原生服务与评测)启动。资产准备好后，终端 B 可运行：

```bash
PI05_CHECKPOINT_STEP=29999 POLICY_HOST=127.0.0.1 POLICY_PORT=8000 EVAL_GPU_ID=1 \
  ./scripts/run_libero_plus.sh libero_spatial
```

入口复用已有 `sim/libero/main.py` 和 Pi_05 wrapper，注入新的 Python / 独立配置，每任务默认 **1 次**，
结果保存在独立 `artifacts/libero-plus/<时间戳>-<PID>/`；可用 `EVAL_RESULT_ROOT` 指定结果位置。
它执行一个完整 suite，不能当作仅一个任务的 smoke；本轮没有运行此模型评测命令。

四组任务数分别是 Spatial 2402、Object 2518、Goal 2591、10 2519，共 **10,030**。
它们使用与普通 LIBERO 相同的 suite 名，但任务集合和预算不同；不能套用 40 任务 / 每任务 50 次的口径。
控制台选择“LIBERO-Plus”后，可评测全部扰动、任一扰动或显式选择来源 suite。每任务固定一次。
相机视角、机器人初始状态、语言指令、光照、背景纹理、传感器噪声和物体布局采用官方 `task_classification.json`。
例如相机视角的 1,599 个任务分布在四个来源 suite。执行仍逐 suite 调度，结果优先按扰动汇报。
每组的 `task_plan.json` 保存实际执行顺序及原始任务 ID，`metrics.json` 保存扰动汇总和逐任务结果。见[控制台说明](../../web/README.md)。

兼容层将 BDDL 路径转换为 Plus 解析扰动后缀所用的字符串，每个任务结束后释放仿真环境。
视频目录保留任务编号并限制长度，完整指令照常传给模型。

## 官方来源

- [LIBERO-Plus 源码与安装/评测说明](https://github.com/sylvestf/LIBERO-plus)
- [官方仿真资产](https://huggingface.co/datasets/Sylvest/LIBERO-plus/tree/main)

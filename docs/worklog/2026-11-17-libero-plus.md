# 2026-11-17：LIBERO-Plus 独立环境与资产下载

## 目标与实施

用户要求配置 LIBERO-Plus 环境，仿真资产下载交给用户运行。
官方说明核对后，沿用现有 LIBERO 基础依赖，在 `workspace/sim/LIBERO-plus` 单独部署，
避免两个同名 `libero` 包及用户级配置相互覆盖。

- 克隆官方源码，固定到 `4976dc30028e805ff8094b55501d532c48fec182`。
- `cp -a --reflink=auto` 复制已有 `sim/libero/.venv`；修正 bin 文本入口前缀、`libero-src.pth`，保留 Python 3.8.20 和原仿真栈。
- `uv pip install --python <plus>/.venv/bin/python 'Wand==0.6.13' 'scikit-image==0.21.0' 'numpy==1.22.4' 'scipy==1.10.1'`，只新增六个扩展包。
- ImageMagick 缺失，使用 `apt download` 拉取六个缺少的运行库包，再用 `dpkg-deb -x` 解到 `<plus>/.runtime/`，配置本地库链接；没有使用 sudo 或修改系统库。
- 专用 `.libero/config.yaml` 指向 Plus 源码和资产；包清单、源码/client 摘要与 deb 名称记录在 `.libero/`，详见[使用手册](../reproduction/libero-plus.md)。
- 新增 `scripts/run_libero_plus.sh`：注入独立解释器、配置和 ImageMagick 路径，支持依赖/资产检查；原生模型评测复用既有 client，每任务默认 1 次，输出独立时间戳目录。
- 新增 `scripts/download_libero_plus_assets.py`：仅下载官方 assets.zip，固定 HF revision 和 SHA-256，支持断点续传、缓存与已有 archive；校验后解压、检查目录、再发布，不覆盖已有资产。

本次没有改普通 LIBERO、原 venv、`~/.libero`、控制台配置或已有运行。
尚未新增控制台 LIBERO-Plus benchmark；Plus 的 10,030 个任务不能套用普通 LIBERO 的固定 40 任务计分。

## 实际验证

| 命令 / 检查 | 结果 |
| --- | --- |
| `./scripts/run_libero_plus.sh --check` | 通过。新解释器 / 包来源、ImageMagick PNG、scikit-image、OpenPI client、四组任务登记、首任务 BDDL 与初始状态读取通过；提示资产待下载 |
| `./scripts/run_libero_plus.sh --check-assets` | 按预期退出 1：资产未下载，不将环境依赖通过误报为仿真可用 |
| 原 `sim/libero/.venv/bin/python scripts/check_libero_client.py <原 main.py>` | 通过，原客户端仍可导入 |
| 官方资产 URL 的 HTTP HEAD | 200，Content-Length 6,395,849,578；未读取资产响应体 |
| `python3 scripts/download_libero_plus_assets.py --dry-run`、启动脚本 `--help` | 通过，只显示来源 / 路径与用法 |
| `python3 -m unittest discover -s tests -p test_libero_plus_assets.py -v` | 五项通过：hash 校验、完整发布、不完整包不发布、已有资产不覆盖、路径越界拒绝；无网络 |
| `bash -n scripts/run_libero_plus.sh` | 通过 |
| `python3 scripts/check_workspace.py` | 通过 |
| `git diff --check` | 通过 |

资产留给用户下载；没有创建、reset 或渲染仿真环境，没有 GPU 模型推理或真实评测成绩。

## 下载后的目录兼容修正

用户已下载并通过 SHA-256 的官方压缩包解压失败。原因是脚本只接受 zip 根目录下的 `assets/`，
而真实包携带打包机器的 `inspire/.../LIBERO-plus-0/assets/` 前缀；首轮仅用标准目录 fixture 验证，漏掉了真实归档布局。
现在识别唯一资产根目录，验证完整原始路径后剥离前缀，流式解压到本地 `assets/`；仍拒绝路径越界、软链接和多个歧义资产根目录。

- `python3 -m unittest discover -s tests -p test_libero_plus_assets.py -q`：7 项通过，增加真实官方路径前缀、文件内容保留和多根目录拒绝检查。
- 实际压缩包目录核对：457,675 个条目，展开约 8.34 GiB，十项必需资产目录/文件均包含；原压缩包保留，修复不要求重新下载。
- `python3 scripts/download_libero_plus_assets.py`：复用用户本地缓存，SHA-256 通过，457,675 个条目全部解压并发布到 `libero/libero/assets/`；完整日志在 `<plus>/.downloads/install.log`，没有重新下载。
- `./scripts/run_libero_plus.sh --check-assets`：退出 0，依赖、任务初始状态与资产目录检查通过；未创建仿真环境。
- 再次执行下载脚本：退出 0，直接显示“该版本资产已安装，无需重复下载”。
- `python3 scripts/check_workspace.py`、`git diff --check`：通过。

当前本机环境与资产安装完成；仿真渲染和模型评测仍未运行。

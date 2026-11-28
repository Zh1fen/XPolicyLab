# 2026-11-17：LIBERO-Plus 控制台接入与视频分组

- 控制台、CLI 和评测队列支持独立的 `libero_plus` benchmark。Pi_05 使用原生 OpenPI 服务，仿真侧使用 Plus 的独立 Python、配置和资产。每任务 1 次，支持单组或全部 10,030 个任务。每组保存日志及视频，严格核对预算后按 episode 汇总。
- 真实仿真短测定位到原客户端传入 BDDL `Path` 时 Plus 字符串解析报错。兼容入口保留扰动后缀，转换路径类型并释放已用环境。最长任务指令有 331 字节，视频目录保留任务编号并限制长度。
- 只读清点真实历史 `c12ee9d2bca042e2`，Spatial、Object、Goal、10 各有 500 段视频。旧服务全局取排序最前的 200 个文件，实际只返回 `libero_10` 的 193 段视频和 7 个非视频文件。页面把各 suite 计数与切换入口放在滚动区上方，超过 25 个任务分页。运行中定期刷新产物，已结束记录打开时读取一次。控制台的定时状态请求省略逐任务明细。
- Playwright 使用隔离历史目录和真实运行的视频文件，在桌面逐组检查 500 段计数，并对每组首个视频做 HTTP Range 读取。检查了 390px 布局、展开任务保留、LIBERO-Plus 表单每任务一次及四组预算。
- 真实 LIBERO-Plus Spatial 的任务 0 和相机扰动任务 258 通过 EGL 初始化、reset、加载初始状态、步进及 RGB 帧形状检查。用 `PI05_CHECKPOINT_STEP=29999 ./scripts/run_libero_plus.sh libero_spatial --help` 检查了真实进程入口与参数解析。
- `python3 -m unittest discover -s tests -p test_evaluation.py -q` 14 项通过，覆盖独立配置、预算和 Plus 队列编排。完整 Pi_05 模型推理与 10,030 任务评测待跑。
- `ROBOLAB_CONVERSION_VERSION=30 policy/Pi_05/openpi/.venv/bin/python -m unittest discover -s tests -q` 共 122 项通过。工作区、Shell、JavaScript 和 diff 检查均通过。

评测资产和正式历史没有改动。下次用根目录 `./start.sh` 启动时加载新版控制台。

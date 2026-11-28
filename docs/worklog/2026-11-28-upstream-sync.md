# 2026-11-28 上游同步

- 本地改动先提交为 `a6750c73`，覆盖控制台、LIBERO-Plus、RoboTwin 2.0 和 Pi_05 推理显存配置。
- 使用 `git fetch origin --prune` 和 `git fetch upstream --prune` 确认分支关系。上游 `main` 从 `f4a351dc` 前进 21 个提交至 `24c49cb3`，本地和 fork 的 `main` 均快进至该版本。
- 上游改动涉及 WebSocket 会话、动作校验、权重路径解析，以及 SANA-Robot、JoyAI-VL 和 MotuBrain2_0 适配。合并到 `dev` 时保留中文 README，将上游的关节和末端动作维度查询接到本地的环境元数据读取入口。
- 上游回归测试沿用独立元数据和服务实例。CI 在测试时额外展开 AHA_WAM 与 ME_Brain_1，验证相应适配器的动作与权重配置，默认工作区仍使用八策略视图。

使用 Pi_05 的 Python 环境运行 `ROBOLAB_CONVERSION_VERSION=30 python -m unittest discover -s tests -q`，154 项全部通过。`python3 scripts/check_workspace.py`、`node --check web/static/app.js`、`git diff --check` 和 CPU 检查 `scripts/smoke_infra.py` 也通过。本次未运行真实模型或仿真评测。

# 2026-11-17：修正客户端解释器与控制台操作

## 用户反馈与根因

用户的 LIBERO 运行 da80a9a903234b0d 在成功加载 Pi_05 checkpoint 后退出，
日志报告 imageio 缺失。只读检查正式历史与日志后进一步确认：依赖已在外部 Python 3.8.20 虚拟环境中安装，
但 Catalog.path / FrozenCatalog.path 的 resolve 把 `.venv/bin/python` 软链接展开到了 uv 的基础解释器，
导致实际执行环境与配置不一致。本轮未重装或替换任何模型/客户端依赖。

同时，原就绪检查仅连接 TCP 后断开，会在正常的 OpenPI ws 服务中触发 opening handshake failed。
控制台原来没有删除记录入口，右上角协议检查只预填表单，也不符合一键检查的预期。

## 修改

- 为可执行文件提供独立的 executable 路径解析：转换为绝对路径但不展开软链接；普通资产仍使用原路径解析。
  LIBERO 快照保存保留 venv 身份的解释器路径，执行与就绪检查共用该路径。
- 加载模型前用客户端解释器导入真实 main.py，检查依赖与入口；失败时展示具体异常，不再先加载大模型。
- 用 OpenPI 原生 HTTP /healthz 检查就绪，避免裸 TCP 导致的假握手错误。
- 列表和详情页增加删除，DELETE API 采用与其他修改请求相同的令牌检查。仅已结束记录可删除，运行中返回 409。
- 删除为逻辑删除：记录从查询、详情、日志和产物 API 隐藏，数据库保留 deleted_at 标记，本地日志和视频保留。
  不自动删除用户既有失败记录，也不清理运行产物。刷新或重启后不会重新出现。
- 右上角改为“自检”，一键运行一次 CPU mock 并打开结果；检查队列与环境接口，不进入新建评测表单。
  仍不计入模型成绩。修正删除与后台轮询相遇时的详情 404 处理。

## 验证

| 检查 | 结果 |
| --- | --- |
| `python3 -m unittest discover -s tests -p test_client_python.py -v` | 两项通过：真实临时 venv 及其独有包、普通/Frozen 解释器解析、错误 realpath 的反例、完整 HTTP 健康请求 |
| `python3 -m unittest discover -s tests -p test_web.py -q` | 19 项通过，包含删除认证、活动状态限制、隐藏产物、重启和保留本地文件 |
| `policy/Pi_05/openpi/.venv/bin/python -m unittest discover -s tests -p test_evaluation.py -v` | 13 项通过，包含预检失败时不启动模型，以及四组评测和取消回归 |
| 真实外部 client：其 `.venv/bin/python scripts/check_libero_client.py <client>/main.py` | 返回 0，输出解释器路径保留 .venv；imageio、LIBERO、OpenPI client 等真实模块导入通过 |
| 原生 OpenPI WebsocketPolicyServer 无模型实例 | /healthz 返回 OK，无 opening handshake failed；未加载任何权重或执行推理 |
| Playwright/Chromium | 一键自检直接进入结果；列表/详情删除、取消确认、刷新后隐藏、390px 布局通过，无脚本错误 |
| 公共工作区检查、JS 语法、git diff --check | 通过 |

真实 client、原生服务健康检查和浏览器 QA 使用隔离实例；未重跑四组 2,000 episodes，未进行 GPU 模型或模拟器评测。
未重启或停止用户当前的控制台进程。后端改动需用户 Ctrl+C 后重新执行 ./start.sh。

最终 `ROBOLAB_CONVERSION_VERSION=30 policy/Pi_05/openpi/.venv/bin/python -m unittest discover -s tests -q`
113 项通过，无跳过，64.955 秒；检查器覆盖 47 份 Markdown、90 个 Python、63 个 shell 文件及八个 adapter。
全量中的旧 demo_policy CPU fixture 曾使用 Pi_05 的数字 step 布局，
现已改为 demo 的通用 checkpoint 根目录，未改变实际模型布局规则。

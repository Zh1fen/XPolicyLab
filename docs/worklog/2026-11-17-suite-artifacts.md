# 2026-11-17：视频按 suite 与任务分组

## 目标与改动

“结果与产物”原先平铺完整文件路径；多组 LIBERO 视频难以浏览。
现在按 suite → 任务 → 视频逐级折叠，显示任务数与视频数，视频链接仅显示文件名。
日志、指标、配置与其他非视频文件另列。只有展开任务才创建视频链接，刷新保留展开状态，清单未变化时复用 DOM。
兼容当前 `suites/<suite>/.../videos/<task>/` 和旧 `results/Libero/<suite>/...` 目录；无 suite 的视频放在“其他视频”。

API 保持 `files` 数据结构，移除最多 200 个文件的截断，防止后面的 suite 和视频被漏掉。
运行目录校验、外部软链接过滤和视频范围读取继续有效。

## 验证

- `python3 -m unittest discover -s tests -p test_web.py -q`：20 项通过；新增四组共 240 个视频的完整列表检查，同时核对公共指标与外部软链接过滤。
- `node --check web/static/app.js`：通过。
- `node artifacts/qa-suite-artifacts/check.cjs`：独立目录/随机端口的 Playwright 验证通过。242 个测试视频按六组展示（四组、旧 LIBERO-90、无 suite 视频），逐任务展开、文件读取、清单未变时 DOM 保留、增加视频后展开状态保留均通过；1440px / 390px 截图完成，无页面异常、无窄屏横向溢出。
- `python3 scripts/check_workspace.py`：通过。
- `git diff --check`：通过。

本次仅验证 HTTP 与展示，浏览器文件为 UI fixture；未运行模型、GPU 或仿真，也未更改正式评测记录或重启用户控制台。

## 2026-11-18 网页内播放

视频条目改为播放按钮，点选后由详情页内的单个播放器加载。切换详情标签页时暂停，关闭播放器或运行详情时释放视频。

- `node artifacts/qa-inline-video/check.cjs`：在隔离目录用 Chromium 播放四组 LIBERO 历史视频，验证没有新标签页、按需请求、HTTP 206 响应、切换视频、暂停、关闭和 390px 布局。
- `python3 -m unittest discover -s tests -p test_web.py -q`：22 项通过。
- `node --check web/static/app.js`、`python3 scripts/check_workspace.py` 与 `git diff --check`：通过。

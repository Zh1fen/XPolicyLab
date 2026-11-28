"""Native OpenPI backends for LIBERO and LIBERO-Plus."""
import copy
import json
import os
import socket
import time
import shutil
import http.client
from ..common import ValidationError
from ..libero import (LIBERO_PLUS_SELECTIONS, LIBERO_PLUS_SUITE_TASKS, LIBERO_SELECTIONS,
                      LIBERO_SUITE_TASKS, libero_suites, libero_metrics, parse_libero_log)
from ..libero_plus import CLASSIFICATION, PERTURBATIONS, load_classification, perturbation_metrics, select_tasks
from ..progress import LIBERO_EPISODE


def configuration(catalog, backend_id):
    base = catalog.config.get("libero", {})
    if backend_id == "libero":
        return base
    conf = {key: value for key, value in base.items() if key not in {"client_python", "timeout_s"}}
    conf.update(catalog.config.get("libero_plus", {}))
    root = catalog.path(conf.get("repo_root", "../../sim/LIBERO-plus"))
    conf["repo_root"] = str(root)
    conf.setdefault("client_python", str(root / ".venv/bin/python"))
    conf.setdefault("timeout_s", 7 * 86400)
    return conf


def describe(catalog, backend_id):
    plus = backend_id == "libero_plus"
    name = "LIBERO-Plus" if plus else "LIBERO"
    libero = configuration(catalog, backend_id)
    selections = LIBERO_PLUS_SELECTIONS if plus else LIBERO_SELECTIONS
    selection_counts = {}
    counts = LIBERO_PLUS_SUITE_TASKS if plus else LIBERO_SUITE_TASKS
    trials = 1 if plus else 50
    gaps = []
    client = catalog.path(libero["client_root"]) if libero.get("client_root") else None
    if client is None or not (client / "main.py").is_file():
        gaps.append(f"配置 {backend_id}.client_root，指向已有 OpenPI 客户端")
    if client is not None:
        python = catalog.executable(libero["client_python"]) if libero.get("client_python") else client / ".venv/bin/python"
        if not python.is_file():
            gaps.append(f"{name} 客户端 Python 不存在")
    if plus:
        root = catalog.path(libero["repo_root"])
        if not (root / ".libero/config.yaml").is_file():
            gaps.append("缺少 LIBERO-Plus 专用配置")
        if not (root / "libero/libero/assets/wall.xml").is_file():
            gaps.append("缺少 LIBERO-Plus 仿真资产")
        try:
            classification = load_classification(root / CLASSIFICATION)
            selection_counts = {key: sum(len(rows) for rows in select_tasks(classification, key).values())
                                for key in ("all", *PERTURBATIONS, *classification)}
            selections = [dict(id="all", label=f"全部扰动 · {selection_counts['all']:,} 任务"),
                          *(dict(id=key, label=f"{label} · {selection_counts[key]:,} 任务")
                            for key, (_, label) in PERTURBATIONS.items()), *LIBERO_PLUS_SELECTIONS[1:]]
        except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
            gaps.append(f"LIBERO-Plus 官方任务分类读取失败：{exc}")
    if not (catalog.root / "policy/Pi_05/openpi/.venv/bin/python").is_file():
        gaps.append("Pi_05 的 OpenPI 环境尚未安装")
    if shutil.which(libero.get("uv_bin", "uv")) is None:
        gaps.append("找不到 uv")
    if not catalog.checkpoints("Pi_05"):
        gaps.append("Pi_05 没有可选本地 checkpoint")
    return dict(id=backend_id, name=name, kind="simulation", uses_episodes=True, requires_checkpoint=True,
                description=f"Pi_05 原生 OpenPI 服务与 {name} 客户端。",
                policies=["Pi_05"], tasks=[item["id"] for item in selections], task_options=selections,
                default_task="all", default_episodes=trials, max_episodes=trials, suite_task_counts=counts,
                selection_task_counts=selection_counts,
                ready=not gaps, gaps=gaps)


def normalize(catalog, raw, params):
    plus = params["benchmark"] == "libero_plus"
    if plus:
        root = catalog.path(configuration(catalog, "libero_plus")["repo_root"])
        plan = select_tasks(load_classification(root / CLASSIFICATION), params["task"])
        suites = list(plan)
        task_count = sum(map(len, plan.values()))
        if params["task"] == "all":
            params["task_label"] = "全部扰动"
        elif params["task"] in PERTURBATIONS:
            params["task_label"] = PERTURBATIONS[params["task"]][1]
    else:
        suites = libero_suites(params["task"])
        task_count = sum(LIBERO_SUITE_TASKS[suite] for suite in suites)
    protocol = "1_trial_per_task" if plus else "50_trials_per_task" if params["episodes"] == 50 else "smoke"
    params.update(tasks=suites, expected_episodes=task_count * params["episodes"],
                  evaluation_protocol=protocol)
    if not params["checkpoint"].rsplit("/", 1)[-1].isdigit():
        raise ValidationError("LIBERO 需要精确到数字 step 的 checkpoint")


def execute(ctx):
    run = ctx.run
    run_id, params = run["id"], run["parameters"]
    root = ctx.catalog.root
    directory = ctx.directory
    backend_id = params["benchmark"]
    plus = backend_id == "libero_plus"
    name = "LIBERO-Plus" if plus else "LIBERO"
    counts = LIBERO_PLUS_SUITE_TASKS if plus else LIBERO_SUITE_TASKS
    config = ctx.catalog.config[backend_id]
    suites = params["tasks"] if "tasks" in params else libero_suites(params["task"])
    plan = None
    if plus and config.get("classification"):
        plan = select_tasks(load_classification(ctx.catalog.path(config["classification"])), params["task"])
        counts = {suite: len(rows) for suite, rows in plan.items()}
        if list(plan) != suites or sum(counts.values()) != params["expected_episodes"]:
            raise ValueError("LIBERO-Plus 分类计划与提交时的评测范围不一致")
    results = []
    trials = params["episodes"]
    progress = ctx.progress(sum(counts[suite] for suite in suites) * trials, "episode")

    def summarize():
        metrics = libero_metrics(suites, params["episodes"], results, plus=plus, suite_tasks=counts)
        if plan is not None:
            metrics["perturbations"] = perturbation_metrics(plan, results)
            if metrics["complete"] and params["task"] in PERTURBATIONS:
                metrics["report_scope"] = "libero_plus_single_perturbation"
        return metrics

    ctx.save_metrics(summarize())
    checkpoint = ctx.catalog.checkpoint_path(params)
    client = ctx.catalog.path(config["client_root"])
    python = ctx.catalog.executable(config["client_python"]) if config.get("client_python") else client / ".venv/bin/python"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(PI05_CHECKPOINT_DIR=str(checkpoint), PI05_CHECKPOINT_STEP=checkpoint.name,
               PI05_RUN_NAME=checkpoint.parent.name, POLICY_PORT=str(port), POLICY_HOST="127.0.0.1",
               POLICY_GPU_ID=str(params["policy_gpu"]), EVAL_GPU_ID=str(params["env_gpu"]), EVAL_SEED=str(params["seed"]),
               LIBERO_CLIENT_ROOT=str(client), LIBERO_PYTHON=str(python), EVAL_RESULT_ROOT=str(directory / "results"),
               UV_BIN=config.get("uv_bin", "uv"), PI05_TRAIN_CONFIG=config.get("train_config", "pi05_libero"),
               OPENPI_ROOT=config.get("openpi_root", str(root / "policy/Pi_05/openpi")),
               MUJOCO_GL=config.get("mujoco_gl", "egl"))
    preflight = [python, root / "scripts/check_libero_client.py", client / "main.py"]
    client_env = env
    if plus:
        wrapper = root / "scripts/run_libero_plus.sh"
        client_env = dict(env, LIBERO_PLUS_ROOT=config["repo_root"], LIBERO_PLUS_PYTHON=str(python),
                          LIBERO_PLUS_TASK_PLAN="")
        preflight = ["bash", wrapper, "--check-assets", "--client", client / "main.py"]
    ctx.stage(f"检查 {name} 客户端")
    try:
        ctx.run_logged(run_id, preflight, client_env,
                       config.get("preflight_timeout_s", 30), directory / "client-check.log")
    except RuntimeError as exc:
        raise RuntimeError(f"{name} 客户端检查失败（{python}）：{exc}") from exc
    ctx.stage("加载 Pi_05 模型")
    policy_env = dict(env, **ctx.catalog.config.get("policy_runtime_environment", {}))
    server = ctx.spawn(run_id, ["bash", root / "policy/Pi_05/serve_libero.sh"], policy_env)
    deadline = time.monotonic() + config.get("startup_timeout_s", 600)
    while True:
        ctx.check(run_id)
        if server.poll() is not None:
            raise RuntimeError("模型服务启动失败，查看日志获取模型侧错误")
        try:
            if health_ready("127.0.0.1", port):
                break
        except (OSError, http.client.HTTPException):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("模型服务启动超时")
        time.sleep(0.2)
    for index, suite in enumerate(suites):
        ctx.check(run_id)
        ctx.stage(f"{name} [{index + 1}/{len(suites)}] {suite}")
        progress.reset_rate()
        base = sum(result["episodes"] for result in results)
        suite_total = counts[suite] * trials
        unit_dir = directory / "suites" / suite
        command = (["bash", wrapper, suite] if plus else
                   ["bash", root / "policy/Pi_05/eval_libero.sh", suite, str(params["episodes"])])
        unit_env = dict(client_env, EVAL_RESULT_ROOT=str(unit_dir / "results"))
        try:
            if plan is not None:
                unit_dir.mkdir(parents=True, exist_ok=True)
                task_plan = unit_dir / "task_plan.json"
                task_plan.write_text(json.dumps(plan[suite], ensure_ascii=False, indent=2) + "\n")
                unit_env["LIBERO_PLUS_TASK_PLAN"] = str(task_plan)
            text = ctx.run_logged(run_id, command, unit_env,
                                  config.get("timeout_s", 86400), unit_dir / "client.log",
                                  on_output=progress.log_counter(LIBERO_EPISODE, base, suite_total))
            results.append(parse_libero_log(text, suite, params["episodes"], counts,
                                            task_plan=plan[suite] if plan is not None else None))
            progress.advance(base + suite_total)
        except Exception:
            metrics = summarize()
            metrics["incomplete_suite"] = suite
            ctx.save_metrics(metrics)
            raise
        metrics = summarize()
        ctx.save_metrics(metrics)
    return metrics


def freeze(catalog, params):
    from ..snapshot import fingerprint
    backend_id = params["benchmark"]
    config = copy.deepcopy(configuration(catalog, backend_id))
    client = catalog.path(config["client_root"])
    config["client_root"] = str(client)
    config["client_python"] = str(catalog.executable(config["client_python"]) if config.get("client_python") else client / ".venv/bin/python")
    config["train_config"] = config.get("train_config", os.environ.get("PI05_TRAIN_CONFIG", "pi05_libero"))
    config["openpi_root"] = str(catalog.path(config.get("openpi_root", os.environ.get("OPENPI_ROOT", str(catalog.root / "policy/Pi_05/openpi")))))
    config["mujoco_gl"] = config.get("mujoco_gl", os.environ.get("MUJOCO_GL", "egl"))
    config["uv_bin"] = shutil.which(config.get("uv_bin", "uv")) or config.get("uv_bin", "uv")
    inputs = [fingerprint(client / "main.py", "LIBERO client")]
    if backend_id == "libero_plus":
        root = catalog.path(config["repo_root"])
        config["classification"] = str(root / CLASSIFICATION)
        inputs.append(fingerprint(root / CLASSIFICATION, "LIBERO-Plus task classification"))
        inputs.append(fingerprint(root / ".libero/config.yaml", "LIBERO-Plus config"))
        for relative in ("scripts/run_libero_plus.sh", "scripts/libero_plus_client.py", "scripts/check_libero_plus.py"):
            inputs.append(fingerprint(catalog.root / relative, "LIBERO-Plus client entry"))
        for relative in ("libero/libero/benchmark/libero_suite_task_map.py", "libero/libero/assets/.robolab-assets.json"):
            if (root / relative).is_file():
                inputs.append(fingerprint(root / relative, "LIBERO-Plus benchmark input"))
    return {backend_id: config}, inputs


def health_ready(host, port):
    connection = http.client.HTTPConnection(host, port, timeout=0.5)
    try:
        connection.request("GET", "/healthz")
        response = connection.getresponse()
        return response.status == 200 and response.read(32).strip() == b"OK"
    finally:
        connection.close()


def checkpoint_choices(base, policy):
    if policy != "Pi_05":
        return None
    choices = []
    if base.is_dir():
        for run in sorted(base.iterdir()):
            if not run.is_dir():
                continue
            steps = [step for step in run.iterdir() if step.is_dir() and step.name.isdigit() and (step / "params").is_dir()]
            for step in sorted(steps, key=lambda step: int(step.name), reverse=True):
                choices.append(dict(id=f"{run.name}/{step.name}", label=f"{run.name} · step {step.name}"))
            if not steps:
                choices.append(dict(id=run.name, label=run.name))
    return choices

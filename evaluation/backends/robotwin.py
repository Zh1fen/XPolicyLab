"""RoboTwin 2.0 with the native simulator client and a RoboLab WS policy."""

import copy
import re
from pathlib import Path
import socket
import subprocess
import time

from ..common import ValidationError
from ..snapshot import fingerprint
from XPolicyLab.utils.nvidia import inventory
from . import standard


POLICY = "LingBot_VLA"
CHECKPOINT = "lingbot-vla-4b-posttrain-robotwin"
ROBOT = "aloha_agilex"
SCENES = {"demo_clean": "干净场景", "demo_randomized": "随机场景"}
PROGRESS = re.compile(rb"Success rate:\s*(?:\x1b\[[\d;]+m)*\d+/(\d+)")


def configuration(catalog):
    config = copy.deepcopy(catalog.config.get("robotwin", {}))
    root = catalog.path(config.get("repo_root", "../../sim/RoboTwin"))
    config.update(
        repo_root=str(root),
        client_python=str(catalog.executable(config.get("client_python", str(root / ".venv/bin/python")))),
        policy_python=str(catalog.executable(config.get("policy_python", "policy/LingBot_VLA/.venv/bin/python"))),
        checkpoint=str(catalog.path(config.get("checkpoint", f"checkpoints/robotwin/{CHECKPOINT}"))),
        qwen_root=str(catalog.path(config.get("qwen_root", "checkpoints/backbones/Qwen2.5-VL-3B-Instruct"))),
    )
    return config


def policy_environment(root, config):
    python = Path(config["policy_python"])
    vendor = root / "policy" / POLICY / "lingbot_vla"
    lerobot = python.parents[1] / "src/lerobot"
    return {"PYTHONPATH": f"{root.parent}:{vendor}:{lerobot}",
            "QWEN25_PATH": config["qwen_root"]}


def describe(catalog, backend_id):
    config = configuration(catalog)
    root = catalog.path(config["repo_root"])
    checkpoint = catalog.path(config["checkpoint"])
    qwen = catalog.path(config["qwen_root"])
    tasks = config.get("tasks", ["adjust_bottle"])
    gaps = []
    for path, message in (
        (root / "scripts/eval_policy_xpolicylab.py", "找不到 RoboTwin 2.0 原生评测客户端"),
        (catalog.executable(config["client_python"]), "缺少 RoboTwin 仿真 Python"),
        (root / "assets/objects/objaverse/list.json", "缺少 RoboTwin 物体资产"),
        (root / "assets/embodiments/aloha-agilex/config.yml", "缺少 ALOHA AgileX 机器人资产"),
    ):
        if not path.is_file():
            gaps.append(message)
    if not tasks or any(not re.fullmatch(r"[a-z0-9_]+", task) or not (root / f"envs/{task}.py").is_file() for task in tasks):
        gaps.append("RoboTwin 任务配置或源码缺失")
    weights = all((checkpoint / file).is_file() for file in ("model.safetensors", "config.json", "lingbotvla_cli.yaml"))
    if not weights:
        gaps.append("缺少 LingBot‑VLA 1.0 RoboTwin checkpoint")
    if not all((qwen / file).is_file() for file in ("config.json", "tokenizer.json", "preprocessor_config.json")):
        gaps.append("缺少 Qwen2.5‑VL tokenizer 或图像处理配置")
    policy_python = catalog.executable(config["policy_python"])
    try:
        installed = policy_python.is_file() and subprocess.run(
            [policy_python, "-c", "import importlib.util as u, sys; sys.exit(not all(u.find_spec(p) for p in ('torch', 'transformers', 'lerobot.common', 'lingbotvla')))"],
            env=policy_environment(catalog.root, config), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        installed = False
    if not installed:
        gaps.append("LingBot‑VLA 推理 Python 依赖尚未安装")
    scenes = [dict(id=name, label=label) for name, label in SCENES.items()
              if (root / f"env_cfg/task_config/{name}.yml").is_file()
              and (name == "demo_clean" or (root / "assets/background_texture/unseen").is_dir())]
    if not scenes:
        gaps.append("缺少 RoboTwin 场景配置")
    gpu_ids = sorted(inventory())
    defaults = {"policy_gpu": gpu_ids[0], "env_gpu": gpu_ids[min(1, len(gpu_ids) - 1)]} if gpu_ids else {}
    return dict(id=backend_id, name="RoboTwin 2.0", kind="simulation", policies=[POLICY],
                requires_checkpoint=True, uses_episodes=True, default_episodes=1, max_episodes=100,
                checkpoints_by_policy={POLICY: [dict(id=CHECKPOINT, label="LingBot‑VLA 1.0 · RoboTwin 4B")] if weights else []},
                tasks=["all", *tasks], registered_tasks=tasks, default_task=tasks[0] if tasks else "all",
                task_options=[dict(id="all", label=f"全部已登记任务 · {len(tasks)} 项"),
                              *(dict(id=task, label=task) for task in tasks)],
                scene_options=scenes, defaults=defaults, ready=not gaps, gaps=gaps)


def checkpoint_path(catalog, params):
    return catalog.path(configuration(catalog)["checkpoint"])


def normalize(catalog, raw, params):
    config = configuration(catalog)
    root = catalog.path(config["repo_root"])
    scene = raw.get("scene", "demo_clean")
    if not isinstance(scene, str) or scene not in SCENES or not (root / f"env_cfg/task_config/{scene}.yml").is_file():
        raise ValidationError("请选择已安装的 RoboTwin 场景")
    if scene == "demo_randomized" and not (root / "assets/background_texture/unseen").is_dir():
        raise ValidationError("随机场景缺少背景纹理")
    task = params["task"]
    tasks = config.get("tasks", ["adjust_bottle"]) if task == "all" else [task]
    params.update(scene=scene, robot=ROBOT, action_type="joint", tasks=tasks,
                  expected_episodes=len(tasks) * params["episodes"], coverage="configured_tasks",
                  evaluation_protocol="robotwin_2_native")


def freeze(catalog, params):
    config = configuration(catalog)
    root = catalog.path(config["repo_root"])
    checkpoint = catalog.path(config["checkpoint"])
    dependencies = [
        fingerprint(root / "scripts/eval_policy_xpolicylab.py", "RoboTwin native client"),
        fingerprint(root / f"env_cfg/task_config/{params['scene']}.yml", "RoboTwin scene"),
        fingerprint(root / f"env_cfg/{ROBOT}.yml", "RoboTwin robot"),
        fingerprint(root / "env_cfg/robot/_robot_info.json", "RoboTwin robot dimensions"),
        fingerprint(checkpoint / "config.json", "LingBot policy config"),
        fingerprint(checkpoint / "lingbotvla_cli.yaml", "LingBot training config"),
    ]
    return {"robotwin": config}, dependencies


def execute(ctx):
    if "robotwin" not in ctx.catalog.config:
        return standard.execute(ctx)
    run_id, params = ctx.run["id"], ctx.run["parameters"]
    root = ctx.catalog.root
    config = ctx.catalog.config["robotwin"]
    robotwin = ctx.catalog.path(config["repo_root"])
    episodes = params["episodes"]
    count = params["expected_episodes"]
    progress = ctx.progress(count, "episode")
    metrics = dict(real_evaluation=True, complete=False, coverage="configured_tasks",
                   tasks=[], expected_tasks=params["tasks"], expected_episodes=count)
    ctx.save_metrics(metrics)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    gpus = inventory()
    policy_gpu = params["policy_gpu"]
    if policy_gpu not in gpus or params["env_gpu"] not in gpus:
        raise ValidationError("RoboTwin 模型或环境 GPU 不存在")
    env = dict(policy_environment(root, config), CUDA_VISIBLE_DEVICES=gpus[policy_gpu][0])
    ctx.stage(f"加载 LingBot‑VLA 1.0 · GPU {policy_gpu}")
    server = ctx.spawn(run_id, [config["policy_python"], root / "setup_policy_server.py",
        "--config-path", root / "policy" / POLICY / "deploy.yml", "--host", "127.0.0.1", "--port", str(port),
        "--overrides", f"task_name={params['task']}", f"env_cfg={ROBOT}", "action_type=joint",
        f"env_cfg_root={str(robotwin / 'env_cfg')!r}", f"checkpoint_path={str(ctx.catalog.checkpoint_path(params))!r}"], env)
    deadline = time.monotonic() + config.get("startup_timeout_s", 600)
    while True:
        ctx.check(run_id)
        if server.poll() is not None:
            ctx.wait(run_id, server)
            raise RuntimeError("LingBot 策略服务提前退出")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            if time.monotonic() >= deadline:
                raise RuntimeError("LingBot 策略服务加载超时")
            time.sleep(0.2)

    for index, task in enumerate(params["tasks"]):
        ctx.stage(f"RoboTwin 2.0 [{index + 1}/{len(params['tasks'])}] {task}")
        progress.reset_rate()
        unit = ctx.directory / "tasks" / task
        client_env = dict(ROBOTWIN_ROOT=str(robotwin), ROBOTWIN_PYTHON=config["client_python"],
                          ROBOTWIN_GPU_ID=str(params["env_gpu"]), ROBOTWIN_RESULT_ROOT=str(unit / "results"))
        command = ["bash", root / "scripts/run_robotwin.sh", "--eval", "--task_name", task,
                   "--policy_name", POLICY, "--port", str(port), "--host", "127.0.0.1",
                   "--env_cfg_type", ROBOT, "--seed", str(params["seed"]), "--test_num", str(episodes),
                   "--task_config", params["scene"]]
        log = unit / "client.log"
        try:
            text = ctx.run_logged(run_id, command, client_env, config.get("timeout_s", 86400), log,
                                  on_output=progress.log_counter(PROGRESS, index * episodes, episodes))
        except RuntimeError as exc:
            if log.is_file() and "cannot create buffer" in log.read_text(errors="replace"):
                raise RuntimeError(
                    f"RoboTwin 环境 GPU {params['env_gpu']} 分配渲染缓冲失败。"
                    f"模型 GPU 为 {policy_gpu}，请检查环境卡的可用显存。"
                ) from exc
            raise
        result = re.findall(r"^Final success rate: (\d+)/(\d+) =", text, re.MULTILINE)
        # Native eval retries seeds that fail before the first action without scoring them.
        scored_errors = text.count("Policy rollout error:") - text.count("env error before first action at seed=")
        if scored_errors > 0 or len(result) != 1:
            raise RuntimeError(f"RoboTwin 任务 {task} 没有有效的完整结果，请查看客户端日志")
        successes, total = map(int, result[0])
        if total != episodes or not 0 <= successes <= total:
            raise RuntimeError(f"RoboTwin 任务 {task} 的结果与预算不一致")
        metrics["tasks"].append(dict(task=task, episodes=total, successes=successes, success_rate=successes / total))
        metrics["complete"] = index + 1 == len(params["tasks"])
        metrics["episodes"] = (index + 1) * episodes
        metrics["successes"] = sum(row["successes"] for row in metrics["tasks"])
        metrics["success_rate"] = metrics["successes"] / metrics["episodes"]
        progress.advance(metrics["episodes"])
        ctx.save_metrics(metrics)
    return metrics

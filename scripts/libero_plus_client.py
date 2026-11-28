"""Run the existing OpenPI LIBERO client with the Plus simulator (Python 3.8)."""

import json
import logging
import os
from pathlib import Path

from check_libero_client import load_client


class VideoDirectory(type(Path())):
    def __truediv__(self, name):
        # The existing client prefixes task directories with a unique task index.
        name = os.fsencode(name)[:240].decode("utf-8", errors="ignore")
        return super().__truediv__(name)


def install_env_factory(client):
    original = client.OffScreenRenderEnv
    current = None

    def close():
        nonlocal current
        if current is not None:
            env, current = current, None
            env.close()

    def create(**settings):
        nonlocal current
        close()
        # Plus parses perturbation suffixes directly from this string.
        settings["bddl_file_name"] = os.fspath(settings["bddl_file_name"])
        current = original(**settings)
        return current

    client.OffScreenRenderEnv = create
    return close


def configure_client(client):
    video_dir = client._video_dir
    client._video_dir = lambda args: VideoDirectory(video_dir(args))
    return install_env_factory(client)


def select_task_plan(client, rows):
    get_benchmarks = client.benchmark.get_benchmark_dict
    names = [row["task_name"] for row in rows]
    indices = [row["task_id"] - 1 for row in rows]

    def filtered_benchmarks():
        def select(constructor):
            def construct():
                suite = constructor()
                selected = [suite.get_task(index) for index in indices]
                if [task.name for task in selected] != names:
                    raise RuntimeError("LIBERO-Plus 分类计划与实际任务表不一致")
                suite.tasks = selected
                suite.n_tasks = len(selected)
                get_task = suite.get_task

                def log_task(index):
                    task = get_task(index)
                    logging.info("ROBOLAB_PLUS_TASK: %s", json.dumps(task.name))
                    return task

                suite.get_task = log_task
                return suite
            return construct

        return {key: select(constructor) for key, constructor in get_benchmarks().items()}

    client.benchmark.get_benchmark_dict = filtered_benchmarks


def main():
    import tyro

    client = load_client(os.environ["LIBERO_PLUS_CLIENT"])
    logging.basicConfig(level=logging.INFO)
    close = configure_client(client)
    if os.environ.get("LIBERO_PLUS_TASK_PLAN"):
        rows = json.loads(Path(os.environ["LIBERO_PLUS_TASK_PLAN"]).read_text())
        select_task_plan(client, rows)
    try:
        tyro.cli(client.eval_libero)
    finally:
        close()


if __name__ == "__main__":
    main()

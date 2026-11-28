"""Select and summarize tasks using the official LIBERO-Plus classification."""

import json

from .libero import LIBERO_PLUS_SUITE_TASKS


CLASSIFICATION = "libero/libero/benchmark/task_classification.json"
PERTURBATIONS = {
    "camera": ("Camera Viewpoints", "相机视角"),
    "robot": ("Robot Initial States", "机器人初始状态"),
    "language": ("Language Instructions", "语言指令"),
    "light": ("Light Conditions", "光照"),
    "background": ("Background Textures", "背景纹理"),
    "noise": ("Sensor Noise", "传感器噪声"),
    "layout": ("Objects Layout", "物体布局"),
}


def load_classification(path):
    data = json.loads(path.read_text())
    category_ids = {category: key for key, (category, _) in PERTURBATIONS.items()}
    result = {}
    for suite, count in LIBERO_PLUS_SUITE_TASKS.items():
        rows = data.get(suite, [])
        if len(rows) != count or len({row["name"] for row in rows}) != count:
            raise ValueError(f"LIBERO-Plus 任务映射与 {suite} 的任务数量不符")
        result[suite] = []
        for index, row in enumerate(rows, 1):
            category = category_ids.get(row["category"])
            difficulty = row["difficulty_level"]
            if row["id"] != index or category is None or (difficulty is not None and difficulty not in range(1, 6)):
                raise ValueError(f"LIBERO-Plus 任务映射无效：{suite} / {index}")
            result[suite].append(dict(task_id=index, task_name=row["name"], perturbation=category,
                                      difficulty_level=difficulty))
    return result


def select_tasks(classification, selection):
    if selection == "all":
        return classification
    if selection in classification:
        return {selection: classification[selection]}
    if selection not in PERTURBATIONS:
        raise ValueError("未知 LIBERO-Plus 评测范围")
    plan = {suite: [row for row in rows if row["perturbation"] == selection]
            for suite, rows in classification.items()}
    plan = {suite: rows for suite, rows in plan.items() if rows}
    if not plan:
        raise ValueError("所选扰动没有登记任务")
    return plan


def perturbation_metrics(plan, results):
    expected = dict.fromkeys(PERTURBATIONS, 0)
    for rows in plan.values():
        for row in rows:
            expected[row["perturbation"]] += 1
    groups = {key: dict(perturbation=key, label=PERTURBATIONS[key][1], expected_episodes=count,
                        successes=0, episodes=0) for key, count in expected.items() if count}
    for result in results:
        for task in result["tasks"]:
            group = groups[task["perturbation"]]
            group["episodes"] += task["episodes"]
            group["successes"] += task["successes"]
    for group in groups.values():
        episodes = group["episodes"]
        if episodes:
            group["success_rate"] = group["successes"] / episodes
    return list(groups.values())

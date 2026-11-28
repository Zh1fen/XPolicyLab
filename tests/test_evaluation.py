"""Evaluation scope, score reconciliation and batch lifecycle, without model dependencies."""

import json
from pathlib import Path
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from XPolicyLab.web.catalog import Catalog, ValidationError
from XPolicyLab.web.evaluation import LIBERO_PLUS_SUITE_TASKS, LIBERO_STANDARD_SUITES, LIBERO_SUITE_TASKS, libero_metrics, libero_suites, parse_libero_log
from XPolicyLab.web.jobs import Manager


def client_log(suite, trials):
    lines = []
    successes = 0
    for task in range(LIBERO_SUITE_TASKS[suite]):
        outcomes = [episode % 2 == 0 for episode in range(trials)]
        lines += [f"Task: task_{task}", *[f"Success: {value}" for value in outcomes],
                  f"Current task success rate: {sum(outcomes) / trials}"]
        successes += sum(outcomes)
    total = LIBERO_SUITE_TASKS[suite] * trials
    return "\n".join([*lines, f"Total success rate: {successes / total}", f"Total episodes: {total}"]) + "\n"


class ScoreTests(unittest.TestCase):
    def test_known_suite_counts_and_standard_versus_extended_scope(self):
        self.assertEqual(libero_suites("all"), list(LIBERO_STANDARD_SUITES))
        self.assertNotIn("libero_90", libero_suites("all"))
        self.assertEqual(sum(LIBERO_SUITE_TASKS[suite] for suite in libero_suites("all_with_90")), 130)

    def test_task_and_total_results_reconcile_from_integer_outcomes(self):
        result = parse_libero_log(client_log("libero_10", 50), "libero_10", 50)
        self.assertEqual((result["episodes"], result["successes"]), (500, 250))
        self.assertEqual(len(result["tasks"]), 10)

    def test_missing_short_inconsistent_and_exception_results_are_rejected(self):
        valid = client_log("libero_10", 2)
        for text in ("", valid.replace("Total episodes: 20", "Total episodes: 19"),
                     valid.replace("Success: True", "Success: False", 1),
                     valid.replace("Current task success rate: 0.5", "Current task success rate: nan", 1),
                     valid + "\nCaught exception: simulator failed"):
            with self.subTest(text=text[-90:]), self.assertRaises(ValueError):
                parse_libero_log(text, "libero_10", 2)

    def test_macro_and_episode_weighted_averages_are_separate(self):
        results = [dict(suite="libero_10", episodes=500, successes=500, success_rate=1),
                   dict(suite="libero_90", episodes=4500, successes=0, success_rate=0)]
        metrics = libero_metrics(["libero_10", "libero_90"], 50, results)
        self.assertEqual(metrics["success_rate"], 0.5)
        self.assertEqual(metrics["weighted_success_rate"], 0.1)
        self.assertEqual(metrics["report_scope"], "extended_with_90")
        partial = libero_metrics(["libero_10", "libero_90"], 50, results[:1])
        self.assertFalse(partial["complete"])
        self.assertNotIn("success_rate", partial)

    def test_task_budget_mismatch_cannot_hide_behind_a_correct_total(self):
        text = client_log("libero_10", 4)
        text = text.replace("Task: task_0\n", "Task: task_0\nSuccess: True\nSuccess: False\n")
        text = text.replace("Task: task_1\nSuccess: True\nSuccess: False\n", "Task: task_1\n")
        with self.assertRaisesRegex(ValueError, "某任务"):
            parse_libero_log(text, "libero_10", 4)

    def test_plus_rejects_reordered_task_ids_even_when_totals_match(self):
        text = client_log("libero_10", 1).replace("Task: task_0", 'ROBOLAB_PLUS_TASK: "task_1"\nTask: task_0')
        for index in range(1, 10):
            name = "task_0" if index == 1 else f"task_{index}"
            text = text.replace(f"Task: task_{index}", f"ROBOLAB_PLUS_TASK: {json.dumps(name)}\nTask: task_{index}")
        plan = [dict(task_name=f"task_{index}") for index in range(10)]
        with self.assertRaisesRegex(ValueError, "实际任务顺序"):
            parse_libero_log(text, "libero_10", 1, task_plan=plan)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="robolab-evaluation-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "checkout"
        (self.root / "configs").mkdir(parents=True)
        (self.root / "configs/policy_workspace.json").write_text(json.dumps({"active_policies": ["Pi_05", "demo_policy"]}))
        self.adapter = self.root / "policy/Pi_05"
        (self.adapter / "checkpoints/run/29999/params").mkdir(parents=True)
        (self.adapter / "openpi/.venv/bin").mkdir(parents=True)
        (self.adapter / "openpi/.venv/bin/python").symlink_to(sys.executable)
        self.client = self.base / "client"
        self.client.mkdir()
        (self.client / "main.py").write_text("class Args: pass\ndef eval_libero(args): pass\n")
        (self.root / "scripts").mkdir()
        shutil.copy2(Path(__file__).resolve().parents[1] / "scripts/check_libero_client.py", self.root / "scripts/check_libero_client.py")
        self.config = dict(libero=dict(client_root=str(self.client), client_python=sys.executable, uv_bin=sys.executable,
                                       startup_timeout_s=5, timeout_s=5),
                           standard={"RoboDojo": dict(eval_env="simulation", tasks=["task_a", "task_b"],
                                                      policies=["Pi_05"], robots=["arx_x5"])},
                           policy_environments={"Pi_05": "uv"})
        self.catalog = Catalog(self.config, self.root)
        self.manager = None

    def parameters(self, **overrides):
        return dict(policy="Pi_05", benchmark="libero", task="all", checkpoint="run/29999", **overrides)

    def test_default_batch_has_four_suites_and_2000_episodes(self):
        params = self.catalog.validate(self.parameters())
        self.assertEqual(params["episodes"], 50)
        self.assertEqual(params["expected_episodes"], 2000)
        self.assertEqual(params["tasks"], list(LIBERO_STANDARD_SUITES))
        self.assertEqual(params["evaluation_protocol"], "50_trials_per_task")
        self.assertNotIn("max_steps", params)  # LIBERO limits come from its native client.
        smoke = self.catalog.validate(self.parameters(episodes=3))
        self.assertEqual(smoke["expected_episodes"], 120)
        self.assertEqual(smoke["evaluation_protocol"], "smoke")

    def test_extended_all_is_explicit_and_unknown_selection_is_rejected(self):
        raw = self.parameters()
        raw["task"] = "all_with_90"
        self.assertEqual(self.catalog.validate(raw)["expected_episodes"], 6500)
        raw["task"] = "libero_100"
        with self.assertRaises(ValidationError):
            self.catalog.validate(raw)

    def prepare_standard(self):
        (self.base / "env_cfg").mkdir()
        (self.base / "env_cfg/arx_x5.yml").touch()
        (self.base / "scripts").mkdir()
        (self.base / "scripts/eval_policy.sh").touch()
        params = self.parameters()
        params.update(benchmark="RoboDojo", task="all", robot="arx_x5")
        with patch("XPolicyLab.web.catalog.shutil.which", return_value=sys.executable):
            return self.catalog.validate(params)

    def test_standard_task_batch_is_a_configured_subset_with_native_budget(self):
        params = self.prepare_standard()
        self.assertEqual(params["tasks"], ["task_a", "task_b"])
        self.assertIsNone(params["episodes"])
        self.assertEqual(params["coverage"], "configured_tasks")
        self.assertEqual(params["evaluation_protocol"], "external_client_config")
        snapshot = self.catalog.snapshot()
        robotwin = next(item for item in snapshot["benchmarks"] if item["id"] == "RoboTwin")
        self.assertFalse(robotwin["ready"])
        self.assertEqual(robotwin["policies"], ["LingBot_VLA"])
        self.assertEqual(robotwin["default_episodes"], 1)
        self.assertTrue(all("Conda" not in gap and "父工作区" not in gap for gap in robotwin["gaps"]))

    def prepare_fake_processes(self, fail_suite="", pause_suite=""):
        # A real TCP subprocess replaces the GPU server; real CLI clients emit fixture results.
        server = self.base / "server.py"
        server.write_text("import os,socket\nprint('FAKE_MODEL_STARTED',flush=True)\nprint('JAX_PREALLOCATE='+os.environ.get('XLA_PYTHON_CLIENT_PREALLOCATE','unset'),flush=True)\ns=socket.socket()\ns.bind(('127.0.0.1',int(os.environ['POLICY_PORT'])))\ns.listen()\nwhile True:\n c,_=s.accept()\n c.recv(4096)\n c.sendall(b'HTTP/1.1 200 OK\\r\\nContent-Length: 3\\r\\nConnection: close\\r\\n\\r\\nOK\\n')\n c.close()\n")
        client = self.base / "evaluate.py"
        client.write_text(
            "import sys,time\nsuite=sys.argv[1];trials=int(sys.argv[2])\n"
            f"if suite == {pause_suite!r}: time.sleep(10)\n"
            "n=90 if suite=='libero_90' else 10\ntotal=0\n"
            "for task in range(n):\n successes=0\n for i in range(trials):\n  outcome=i%2==0\n  successes+=outcome\n  print(f'Success: {outcome}',flush=True)\n total+=successes\n print(f'Current task success rate: {successes/trials}',flush=True)\n"
            "print(f'Total success rate: {total/(n*trials)}',flush=True)\n"
            f"reported = n * trials - int(suite == {fail_suite!r})\nprint('Total episodes:', reported, flush=True)\n"
        )
        for name, target in (("serve_libero.sh", server), ("eval_libero.sh", client)):
            (self.adapter / name).write_text(f"#!/bin/bash\nexec {shlex.quote(sys.executable)} -u {shlex.quote(str(target))} \"$@\"\n")
        self.manager = Manager(self.catalog, self.base / "history")
        self.addCleanup(self.manager.close)

    def finish(self, run_id):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            run = self.manager.store.get(run_id)
            if run["status"] not in {"queued", "running", "cancelling"}:
                return run
            time.sleep(0.03)
        self.fail("fixture evaluation did not finish")

    def enqueue(self, params):
        with patch("XPolicyLab.evaluation.catalog.shutil.which", return_value=sys.executable):
            return self.manager.create(params)["id"]

    def test_preflight_failure_prevents_loading_the_model(self):
        self.prepare_fake_processes()
        (self.client/"main.py").write_text("raise ModuleNotFoundError('fixture dependency missing')\n")
        run_id=self.enqueue(self.catalog.validate(self.parameters(episodes=2)))
        result=self.finish(run_id)
        self.assertEqual(result["status"],"failed")
        self.assertIn("客户端检查失败",result["error"])
        self.assertIn("fixture dependency missing",result["error"])
        text=(self.manager.store.directory(run_id)/"console.log").read_text()
        self.assertNotIn("FAKE_MODEL_STARTED",text)

    def test_four_suite_batch_loads_once_and_saves_each_suite(self):
        self.prepare_fake_processes()
        run_id = self.enqueue(self.catalog.validate(self.parameters()))
        run = self.finish(run_id)
        self.assertEqual(run["status"], "succeeded", run["error"])
        self.assertEqual(run["metrics"]["episodes"], 2000)
        self.assertEqual(run["metrics"]["successes"], 1000)
        self.assertEqual(run["metrics"]["success_rate"], 0.5)
        self.assertEqual(run["metrics"]["report_scope"], "libero_four_suites")
        directory = self.manager.store.directory(run_id)
        self.assertEqual((directory / "console.log").read_text().count("FAKE_MODEL_STARTED"), 1)
        for suite in LIBERO_STANDARD_SUITES:
            self.assertTrue((directory / "suites" / suite / "client.log").is_file())
        self.assertTrue(json.loads((directory / "metrics.json").read_text())["complete"])

    def test_plus_filters_a_perturbation_across_suites_and_keeps_official_ids(self):
        from XPolicyLab.evaluation.libero_plus import CLASSIFICATION, PERTURBATIONS

        self.prepare_fake_processes()
        plus = self.base / "LIBERO-plus"
        (plus / ".libero").mkdir(parents=True)
        (plus / ".libero/config.yaml").write_text("{}")
        (plus / "libero/libero/assets").mkdir(parents=True)
        (plus / "libero/libero/assets/wall.xml").touch()
        classification = plus / CLASSIFICATION
        classification.parent.mkdir(parents=True)
        categories = [category for category, _ in PERTURBATIONS.values()]
        mapping = {
            suite: [dict(id=i + 1, name=f"{suite}_{i}", category=categories[i % 7], difficulty_level=None if i == 0 else 1)
                    for i in range(count)]
            for suite, count in LIBERO_PLUS_SUITE_TASKS.items()
        }
        classification.write_text(json.dumps(mapping))
        self.config["libero_plus"] = dict(repo_root=str(plus), client_python=sys.executable, timeout_s=5)
        for name in ("libero_plus_client.py", "check_libero_plus.py"):
            (self.root / "scripts" / name).touch()
        script = self.root / "scripts/run_libero_plus.sh"
        script.write_text(
            "#!/bin/bash\nset -eu\n"
            f'test "$LIBERO_PLUS_ROOT" = {shlex.quote(str(plus))}\n'
            'if [[ "$1" == "--check-assets" ]]; then echo "PLUS_CHECK"; exit 0; fi\n'
            f"exec {shlex.quote(sys.executable)} - <<'PY'\n"
            "import json,os\n"
            "plan=json.load(open(os.environ['LIBERO_PLUS_TASK_PLAN']))\n"
            "assert all(row['perturbation']=='camera' for row in plan)\n"
            "for row in plan:\n"
            " print('ROBOLAB_PLUS_TASK:', json.dumps(row['task_name']))\n"
            " print('Success: True\\nCurrent task success rate: 1.0')\n"
            "print('Total success rate: 1.0')\n"
            "print('Total episodes:', len(plan))\nPY\n"
        )
        raw = self.parameters()
        raw.update(benchmark="libero_plus")
        params = self.catalog.validate(raw)
        self.assertEqual(params["expected_episodes"], sum(LIBERO_PLUS_SUITE_TASKS.values()))
        self.assertEqual(params["episodes"], 1)
        with self.assertRaises(ValidationError):
            self.catalog.validate(dict(raw, episodes=50))
        with self.assertRaises(ValidationError):
            self.catalog.validate(dict(raw, task="libero_90"))
        self.assertEqual(self.catalog.validate(dict(raw, task="libero_10"))["expected_episodes"], 2519)
        expected = sum(sum(row["category"] == categories[0] for row in rows) for rows in mapping.values())
        run_id = self.enqueue(dict(raw, task="camera"))
        run = self.finish(run_id)
        self.assertEqual(run["status"], "succeeded", run["error"])
        self.assertEqual(run["metrics"]["episodes"], expected)
        self.assertEqual(run["metrics"]["report_scope"], "libero_plus_single_perturbation")
        self.assertEqual(run["metrics"]["perturbations"], [
            dict(perturbation="camera", label="相机视角", expected_episodes=expected,
                 successes=expected, episodes=expected, success_rate=1.0)
        ])
        self.assertEqual([result["suite"] for result in run["metrics"]["suites"]], list(mapping))
        self.assertEqual(run["metrics"]["suites"][0]["tasks"][1]["task_id"], 8)
        directory = self.manager.store.directory(run_id)
        self.assertIn("PLUS_CHECK", (directory / "client-check.log").read_text())
        self.assertTrue((directory / "suites/libero_10/task_plan.json").is_file())

    def test_incomplete_second_suite_fails_and_preserves_first_suite(self):
        self.prepare_fake_processes(fail_suite="libero_object")
        run_id = self.enqueue(self.catalog.validate(self.parameters(episodes=2)))
        run = self.finish(run_id)
        self.assertEqual(run["status"], "failed")
        self.assertIn("预算不完整", run["error"])
        self.assertEqual([suite["suite"] for suite in run["metrics"]["suites"]], ["libero_spatial"])
        self.assertFalse(run["metrics"]["complete"])
        self.assertNotIn("success_rate", run["metrics"])

    def test_cancel_batch_preserves_completed_suites(self):
        self.prepare_fake_processes(pause_suite="libero_object")
        run_id = self.enqueue(self.catalog.validate(self.parameters(episodes=2)))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            run = self.manager.store.get(run_id)
            if "[2/4]" in run["stage"]:
                break
            time.sleep(0.02)
        else:
            self.fail("second suite never started")
        self.manager.cancel(run_id)
        run = self.finish(run_id)
        self.assertEqual(run["status"], "cancelled")
        self.assertEqual(len(run["metrics"]["suites"]), 1)
        self.assertFalse(run["metrics"]["complete"])

    def test_standard_batch_executes_each_task_without_inventing_success_scores(self):
        params = self.prepare_standard()
        self.prepare_fake_processes()
        (self.adapter / "eval.sh").write_text('#!/bin/bash\nset -e\nprintf "TASK=%s\\n" "$2"\n')
        run_id = self.enqueue(params)
        run = self.finish(run_id)
        self.assertEqual(run["status"], "succeeded", run["error"])
        self.assertEqual([task["task"] for task in run["metrics"]["tasks"]], ["task_a", "task_b"])
        self.assertNotIn("success_rate", run["metrics"])
        self.assertTrue(run["metrics"]["complete"])


if __name__ == "__main__":
    unittest.main()

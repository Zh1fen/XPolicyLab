"""RoboTwin runtime for local diagnostics and the official remote policy client."""

import argparse
import gc
import os
from pathlib import Path
import shutil
import sys


def select_gpu():
    from XPolicyLab.utils.nvidia import inventory

    index = int(os.environ.get("ROBOTWIN_GPU_ID", "0"))
    devices = inventory()
    if index not in devices:
        raise RuntimeError(f"RoboTwin 找不到物理 GPU {index}")
    uuid, pci = devices[index]
    os.environ["CUDA_VISIBLE_DEVICES"] = uuid
    print(f"RoboTwin 物理 GPU {index} · PCI {pci} · 进程内 cuda:0", flush=True)


def render_scene(config=None):
    import sapien

    if config is not None:
        sapien.physx.set_scene_config(config)
    return sapien.Scene([sapien.physx.PhysxCpuSystem(), sapien.render.RenderSystem(sapien.Device("cuda:0"))])


def configure_native_renderer():
    import sapien
    import sapien.core as core

    class BoundRenderer(core.SapienRenderer):
        def __init__(self, **kwargs):
            sapien.render.SapienRenderer.__init__(self, sapien.Device("cuda:0"))

    def create_scene(self, config=None):
        return render_scene(config if config is not None else sapien.SceneConfig())

    # RoboTwin initializes both SAPIEN's legacy renderer and its scene system.
    core.SapienRenderer = BoundRenderer
    core.Engine.create_scene = create_scene


class EpisodeTask:
    """Release the previous scene before the native client initializes the next."""

    def __init__(self, factory):
        object.__setattr__(self, "_factory", factory)
        object.__setattr__(self, "_task", factory())
        object.__setattr__(self, "_started", False)

    def __getattr__(self, name):
        return getattr(self._task, name)

    def __setattr__(self, name, value):
        setattr(self._task, name, value)

    def setup_demo(self, **kwargs):
        if self._started:
            import sapien
            import torch

            # The native evaluator owns these counters across scene instances.
            counts = {name: getattr(self._task, name) for name in ("suc", "test_num") if hasattr(self._task, name)}
            object.__setattr__(self, "_task", None)
            gc.collect()
            sapien.render.clear_cache()
            torch.cuda.empty_cache()
            task = self._factory()
            for name, value in counts.items():
                setattr(task, name, value)
            object.__setattr__(self, "_task", task)
        object.__setattr__(self, "_started", True)
        return self._task.setup_demo(**kwargs)


def check_environment():
    from importlib.metadata import version

    import torch

    missing = [name for name in ("embodiments", "objects", "background_texture")
               if not (Path("assets") / name).is_dir()]
    for name in ("torch", "sapien", "numpy", "mplib", "toppra"):
        print(f"{name} {version(name)}")
    if not torch.cuda.is_available():
        raise RuntimeError("RoboTwin 解释器无法访问 CUDA")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("未找到 ffmpeg 二进制程序")
    from curobo.cuda_robot_model.cuda_robot_model import CudaRobotModel
    from curobo.types.base import TensorDeviceType
    from curobo.types.robot import RobotConfig
    from curobo.util_file import get_robot_path, join_path, load_yaml

    device = TensorDeviceType()
    config = load_yaml(join_path(get_robot_path(), "franka.yml"))["robot_cfg"]["kinematics"]
    robot = RobotConfig.from_basic(config["urdf_path"], config["base_link"], config["ee_link"], device)
    model = CudaRobotModel(robot.kinematics)
    position = model.get_state(torch.zeros((1, model.get_dof()), **device.as_torch_dict())).ee_position
    if position.shape != (1, 3) or not torch.isfinite(position).all().item():
        raise RuntimeError("CuRobo 运动学输出异常")
    print(f"CUDA {torch.version.cuda} / {torch.cuda.get_device_name(0)}")
    print("CuRobo GPU 正运动学通过")
    if (Path("assets/objects/objaverse/list.json")).is_file():
        from envs.adjust_bottle import adjust_bottle
        print("官方任务 adjust_bottle 导入通过")
    if missing:
        print("资产待安装：" + ", ".join(missing))
    else:
        print("机器人、物体和背景资产目录存在")


def check_render():
    import numpy as np
    import sapien
    from sapien import render

    render.set_camera_shader_dir("rt")
    render.set_ray_tracing_samples_per_pixel(2)
    render.set_ray_tracing_path_depth(8)
    render.set_ray_tracing_denoiser("oidn")
    scene = render_scene()
    scene.add_ground(0)
    scene.set_ambient_light([0.5, 0.5, 0.5])
    scene.add_directional_light([0, 0, -1], [1, 1, 1])
    builder = scene.create_actor_builder()
    builder.add_box_visual(half_size=[0.2, 0.2, 0.2], material=[0.8, 0.2, 0.1])
    builder.build_static().set_pose(sapien.Pose([1, 0, 0.5]))
    camera = scene.add_camera("smoke", 64, 64, 1, 0.01, 10)
    camera.set_entity_pose(sapien.Pose([0, 0, 0.5]))
    scene.step()
    scene.update_render()
    camera.take_picture()
    color = camera.get_picture("Color")
    if color.shape != (64, 64, 4) or not np.isfinite(color).all() or np.ptp(color[..., :3]) == 0:
        raise RuntimeError("SAPIEN 离屏图像为空或包含无效像素")
    print(f"SAPIEN Vulkan 光追离屏渲染通过：{color.shape} · PCI {scene.render_system.device.pci_string}")


def evaluate():
    root = Path.cwd()
    repo = Path(__file__).resolve().parents[1]
    required = [root / "assets/embodiments", root / "assets/objects/objaverse/list.json"]
    if any(not path.exists() for path in required):
        raise RuntimeError("缺少 RoboTwin 机器人或物体资产，请先运行 download_robotwin_assets.py --clean")
    sys.path[:0] = [str(root), str(repo.parent)]
    from scripts import eval_policy_xpolicylab as native

    args = native.parse_args()
    if not args["eval_batch"]:
        configure_native_renderer()
        original_factory = native.class_decorator
        native.class_decorator = lambda task_name: EpisodeTask(lambda: original_factory(task_name))
    args["xpolicylab_root"] = str(repo)
    args["device_id"] = "0"
    if output := os.environ.get("ROBOTWIN_RESULT_ROOT"):
        build_save_dir = native.build_eval_save_dir
        native.build_eval_save_dir = lambda *args: Path(output).resolve() / build_save_dir(*args)
    scene = args["task_config"]
    if scene != "demo_clean" and not (root / "assets/background_texture").is_dir():
        raise RuntimeError("缺少背景纹理，请运行 download_robotwin_assets.py 安装完整资产")
    if args["eval_batch"]:
        native.main_batch(args)
    else:
        native.main(args)


def main():
    repo = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo.parent))
    if sys.argv[1:2] == ["eval"]:
        sys.argv.pop(1)
        select_gpu()
        evaluate()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "render"))
    args = parser.parse_args()
    select_gpu()
    if args.mode == "render":
        check_render()
    else:
        check_environment()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc

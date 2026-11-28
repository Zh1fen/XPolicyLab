#!/usr/bin/env python3
"""用实际 LIBERO-Plus Python 检查包来源、任务登记和扩展依赖（兼容 Python 3.8）。"""

import argparse
import contextlib
import io
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_root", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--check-assets", action="store_true")
    parser.add_argument("--client", type=Path)
    args = parser.parse_args()
    from wand.image import Image
    from wand.version import MAGICK_VERSION
    from skimage.filters import gaussian
    from openpi_client import image_tools, websocket_client_policy
    import imageio
    import numpy as np
    from libero.libero import benchmark, get_libero_path
    from libero.libero.envs import OffScreenRenderEnv

    root = args.repo_root.resolve()
    Path(benchmark.__file__).resolve().relative_to(root)
    assets = Path(get_libero_path("assets"))
    if assets.resolve() != root / "libero/libero/assets":
        raise RuntimeError("LIBERO-Plus 资产配置指向了其他目录：" + str(assets))
    if args.client:
        from check_libero_client import load_client
        from libero_plus_client import configure_client
        configure_client(load_client(args.client))
    with Image(width=16, height=16, background="white") as image:
        assert image.make_blob("PNG"), "ImageMagick PNG 编码失败"
    assert gaussian(np.zeros((4, 4)), sigma=1).shape == (4, 4)
    counts = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for name in ("libero_spatial", "libero_object", "libero_goal", "libero_10"):
            suite = benchmark.get_benchmark_dict()[name]()
            counts[name] = suite.n_tasks
            assert Path(suite.get_task_bddl_file_path(0)).is_file(), name + " 缺少 BDDL"
            assert len(suite.get_task_init_states(0)) >= 1, name + " 缺少初始状态"
    if counts != dict(libero_spatial=2402, libero_object=2518, libero_goal=2591, libero_10=2519):
        raise RuntimeError("LIBERO-Plus 任务集合与已验证版本不一致：" + str(counts))
    print("Python：" + sys.executable)
    print("源码：" + str(root))
    print("ImageMagick：" + MAGICK_VERSION)
    print("任务：" + ", ".join(f"{name}={count}" for name, count in counts.items()))
    print("依赖、OpenPI 客户端、包来源、BDDL 与首任务初始状态检查通过（未创建仿真环境）。")
    required = ("articulated_objects", "new_objects", "scenes", "stable_hope_objects",
                "stable_scanned_objects", "textures", "turbosquid_objects",
                "serving_region.xml", "wall_frames.stl", "wall.xml")
    missing = [name for name in required if not (assets / name).exists()]
    if missing:
        print("仿真资产待下载：" + str(assets))
        print("运行：python3 scripts/download_libero_plus_assets.py")
        if args.check_assets:
            return 1
    else:
        print("仿真资产目录检查通过；未运行渲染或模型评测。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

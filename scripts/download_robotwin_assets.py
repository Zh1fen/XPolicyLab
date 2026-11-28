#!/usr/bin/env python3
"""下载、校验和安装官方 RoboTwin 2.0 仿真资产。"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[3] / "sim/RoboTwin"
REVISION = "3dc3b798668feb99ac61cc9086d84cbcc3d79186"
SOURCE = f"https://huggingface.co/datasets/TianxingChen/RoboTwin2.0/resolve/{REVISION}"
ARCHIVES = {
    "embodiments": (219847741, "85ffeff55a5066def5931224a85cfa3f8abaa1fbf779bd17789a7fb3f85bc789"),
    "objects": (3737778549, "6aa56b3cf1e1064f7c809308144da36b00815f8b137fef2d7e4de856f8becf27"),
    "background_texture": (10970687027, "54ede0fb5b783e0faa2bc98720d3affd6ca3bb9280b225b48c1aafaf31473070"),
}


def install_archive(cache, assets, name):
    size, checksum = ARCHIVES[name]
    target = assets / name
    marker = target / ".robolab-asset.json"
    if marker.is_file() and json.loads(marker.read_text()).get("sha256") == checksum:
        print(f"{name} 已安装", flush=True)
        return
    if target.exists() or target.is_symlink():
        raise ValueError(f"已有资产目录，请确认后另存或使用现有资产：{target}")

    archive = cache / f"{name}.zip"
    if not archive.is_file():
        partial = archive.with_suffix(".zip.part")
        previous = partial.stat().st_size if partial.exists() else 0
        if shutil.disk_usage(cache).free < size - previous:
            raise ValueError(f"下载空间不足：{cache}")
        if previous < size:
            print(f"下载 {name}（{size / 1e9:.2f} GB），中断后可重跑续传", flush=True)
            subprocess.run(["curl", "--fail", "--location", "--retry", "5", "--retry-all-errors",
                            "--continue-at", "-", "--connect-timeout", "30", "--output", str(partial),
                            f"{SOURCE}/{name}.zip"], check=True)
        archive = partial

    print(f"校验 {archive.name}", flush=True)
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != checksum:
        raise ValueError(f"SHA-256 不匹配：{archive}")
    if archive.suffix == ".part":
        archive = archive.rename(cache / f"{name}.zip")

    with zipfile.ZipFile(archive) as book:
        if shutil.disk_usage(assets).free < sum(item.file_size for item in book.infolist()):
            raise ValueError(f"解压空间不足：{assets}")
        print(f"解压 {name}", flush=True)
        with tempfile.TemporaryDirectory(dir=assets, prefix=f".{name}-") as tmp:
            staged = Path(tmp)
            for item in book.infolist():
                path = PurePosixPath(item.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in item.filename or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError(f"归档路径无效：{item.filename}")
                if "__MACOSX" in path.parts or path.name == ".DS_Store":
                    continue
                book.extract(item, staged)
            unpacked = staged / name
            if not unpacked.is_dir() or not any(unpacked.iterdir()):
                raise ValueError(f"归档中找不到非空的 {name}/")
            (unpacked / marker.name).write_text(json.dumps({"revision": REVISION, "sha256": checksum}) + "\n")
            unpacked.rename(target)
    print(f"安装完成 {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    parser.add_argument("--clean", action="store_true", help="只安装干净场景所需的机器人和物体")
    parser.add_argument("--dry-run", action="store_true", help="显示文件及大小")
    args = parser.parse_args()
    root = args.repo_root.expanduser().resolve()
    names = tuple(ARCHIVES)[:2] if args.clean else tuple(ARCHIVES)
    print(f"RoboTwin：{root}")
    for name in names:
        print(f"  {name}.zip  {ARCHIVES[name][0] / 1e9:.2f} GB")
    if args.dry_run:
        return
    configure = root / "scripts/update_embodiment_config_path.py"
    if not configure.is_file():
        parser.error(f"找不到 RoboTwin 源码：{root}")
    cache = root / ".downloads"
    cache.mkdir(exist_ok=True)
    for name in names:
        install_archive(cache, root / "assets", name)
    subprocess.run([sys.executable, str(configure)], cwd=root, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"RoboTwin 资产安装失败：{exc}") from exc

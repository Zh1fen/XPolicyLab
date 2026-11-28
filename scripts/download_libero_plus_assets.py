#!/usr/bin/env python3
"""下载、校验并安装官方 LIBERO-Plus 仿真资产；仅依赖 Python 标准库与 curl。"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile
import zipfile


REVISION = "dd2bd61b7d9a6fef1abc52d606e983b41886a149"
SHA256 = "96764a4bfbdaea98d4411598caeab235458318fe0f549611b93d1a323027b3cf"
URL = f"https://huggingface.co/datasets/Sylvest/LIBERO-plus/resolve/{REVISION}/assets.zip"
DEFAULT_ROOT = Path(__file__).resolve().parents[1].parent.parent / "sim/LIBERO-plus"
REQUIRED = (
    "articulated_objects", "new_objects", "scenes", "stable_hope_objects",
    "stable_scanned_objects", "textures", "turbosquid_objects",
    "serving_region.xml", "wall_frames.stl", "wall.xml",
)


def verify_archive(archive):
    print("校验 SHA-256…", flush=True)
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError(f"资产校验失败，请检查或重新下载：{archive}")


def asset_members(bundle):
    """识别唯一 assets 根目录，并剥离官方归档携带的打包机器路径。"""
    entries, roots = [], set()
    for member in bundle.infolist():
        path = PurePosixPath(member.filename)
        if not path.parts:
            continue
        if path.is_absolute() or ".." in path.parts or "\\" in member.filename:
            raise ValueError(f"压缩包含无效路径：{member.filename}")
        if stat.S_ISLNK(member.external_attr >> 16):
            raise ValueError(f"压缩包含软链接：{member.filename}")
        if "__MACOSX" in path.parts or path.name == ".DS_Store":
            continue
        entries.append((member, path))
        if "assets" in path.parts:
            roots.add(PurePosixPath(*path.parts[:path.parts.index("assets") + 1]))
    if len(roots) != 1:
        raise ValueError("压缩包必须包含唯一的 assets/ 目录，识别到：" + str(sorted(map(str, roots))))
    root = roots.pop()
    prefix = root.parts
    members = []
    for member, path in entries:
        if path.parts[:len(prefix)] == prefix:
            members.append((member, PurePosixPath(*path.parts[len(prefix) - 1:])))
        elif not (member.is_dir() and prefix[:len(path.parts)] == path.parts):
            raise ValueError(f"压缩包含 assets/ 之外的文件：{member.filename}")
    return root, members


def extract_assets(archive, destination):
    """先解到临时目录，完整校验后才发布；不覆盖已有资产。"""
    if destination.exists():
        raise ValueError(f"目标已存在，未覆盖：{destination}")
    with zipfile.ZipFile(archive) as bundle:
        root, members = asset_members(bundle)
        print(f"识别资产目录：{root}/", flush=True)
        expanded_size = sum(member.file_size for member, _ in members)
        if shutil.disk_usage(destination.parent).free < expanded_size + 1024**3:
            raise ValueError(f"解压需要至少 {expanded_size / 1024**3 + 1:.1f} GiB 可用空间")
        print(f"解压 {len(members)} 项，约 {expanded_size / 1024**3:.1f} GiB…", flush=True)
        with tempfile.TemporaryDirectory(prefix=".assets-extract-", dir=destination.parent) as staging:
            for index, (member, relative) in enumerate(members, 1):
                target = Path(staging).joinpath(*relative.parts)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(member) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                if index % 1000 == 0 or index == len(members):
                    print(f"  {index}/{len(members)}", flush=True)
            extracted = Path(staging) / "assets"
            missing = [name for name in REQUIRED if not (extracted / name).exists()]
            if missing:
                raise ValueError("资产目录不完整：" + ", ".join(missing))
            (extracted / ".robolab-assets.json").write_text(
                json.dumps({"source": URL, "revision": REVISION, "sha256": SHA256}, indent=2) + "\n"
            )
            extracted.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=DEFAULT_ROOT, help="LIBERO-plus 源码目录")
    parser.add_argument("--cache-dir", type=Path, help="下载缓存；默认 <repo>/.downloads")
    parser.add_argument("--archive", type=Path, help="使用已下载的官方 assets.zip，仍执行 SHA-256 校验")
    parser.add_argument("--dry-run", action="store_true", help="只显示下载来源与安装位置")
    args = parser.parse_args()
    root = args.repo_root.expanduser().absolute()
    destination = root / "libero/libero/assets"
    archive = args.archive.expanduser().absolute() if args.archive else (args.cache_dir or root / ".downloads").expanduser().absolute() / "assets.zip"
    print(f"来源：{URL}\n压缩包：{archive}\n安装到：{destination}\n下载约 6.4 GB，保留压缩包以便复用。", flush=True)
    if args.dry_run:
        return
    if not (root / "libero/libero/benchmark").is_dir():
        parser.error(f"找不到 LIBERO-plus 源码：{root}")
    marker = destination / ".robolab-assets.json"
    if marker.is_file() and json.loads(marker.read_text()).get("sha256") == SHA256:
        if all((destination / name).exists() for name in REQUIRED):
            print("该版本资产已安装，无需重复下载。")
            return
    if destination.exists():
        parser.error(f"资产目录已存在且未通过本脚本的版本/完整性检查，未覆盖：{destination}")
    if args.archive and not archive.is_file():
        parser.error(f"找不到本地压缩包：{archive}")
    if not archive.exists():
        if not shutil.which("curl"):
            parser.error("需要 curl 下载；或用 --archive 指定已下载的 assets.zip")
        archive.parent.mkdir(parents=True, exist_ok=True)
        partial = archive.with_suffix(".zip.part")
        print("开始下载（支持断点续传，重新运行相同命令即可继续）…", flush=True)
        subprocess.run([
            "curl", "--fail", "--location", "--continue-at", "-", "--retry", "5",
            "--retry-delay", "3", "--connect-timeout", "30", "--output", str(partial), URL,
        ], check=True)
        verify_archive(partial)
        partial.rename(archive)
    else:
        verify_archive(archive)
    extract_assets(archive, destination)
    print(f"资产安装完成：{destination}\n下一步：./scripts/run_libero_plus.sh --check-assets", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"LIBERO-Plus 资产安装失败：{exc}")

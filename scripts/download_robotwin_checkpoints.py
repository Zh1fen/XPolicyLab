#!/usr/bin/env python3
"""下载 RoboTwin 2.0 的 LingBot-VLA 1.0 和 Pi_05 推理权重。"""

import argparse
from dataclasses import dataclass
import fcntl
import hashlib
from pathlib import Path
import shutil
import subprocess
import time
from urllib.parse import urlsplit


DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "checkpoints" / "robotwin"
DEFAULT_HF_ENDPOINT = "https://huggingface.co"


@dataclass(frozen=True)
class Checkpoint:
    repo: str
    revision: str
    files: dict[str, tuple[int, str]]

    @property
    def directory(self) -> str:
        return self.repo.split("/", 1)[1]


CHECKPOINTS = {
    "lingbot-vla": Checkpoint(
        "robbyant/lingbot-vla-4b-posttrain-robotwin",
        "fb71a2c9749ccfedbb7290c2c3f0e5e7c7305c9e",
        {
            "config.json": (318, "8efc57865697ab53397a5c68670b6dc9d3125bac7a0db35c385c1a789fae2969"),
            "lingbotvla_cli.yaml": (3056, "fd4429c35585fd894d69087ae104ee63ba8da9f430c324ede40aaf79e3a30141"),
            "model.safetensors": (16789932052, "12153da33b2712d1e17a35a334596f205bb95b6dcd6ad8725ef5d27d6d968752"),
        },
    ),
    "pi05": Checkpoint(
        "motus-robotics/pi0.5_robotwin2",
        "effc6e1a99bd4d0edf9447e8ba313def67649cfe",
        {
            "assets/pi0.5_clean_randomize_joint_training/norm_stats.json": (
                3470, "1dce5ceb9a98eaa6ae587795e0e8977dc3ce046a7ba0a5ec07858ea896ed1adb",
            ),
            "model.safetensors": (7473091464, "de8e03a445f3e0af417a9d61a903d342fca5b6a5b4fdc6f20445e14ad25692eb"),
        },
    ),
}


def verify(path: Path, size: int, checksum: str) -> None:
    if path.stat().st_size != size:
        raise ValueError(f"文件大小不符：{path}。请检查该文件后重试。")
    print(f"  校验 {path.name} 的 SHA-256", flush=True)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != checksum:
        raise ValueError(f"SHA-256 不匹配：{path}。请移走该文件后重试。")


def download_file(url: str, target: Path, size: int, checksum: str) -> None:
    if target.exists():
        verify(target, size, checksum)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset < size:
        if shutil.disk_usage(target.parent).free < size - offset:
            raise ValueError(f"下载空间不足：{target.parent}")
        print(f"  下载 {target.name}", flush=True)
        command = [
            "curl", "--fail", "--location", "--continue-at", "-",
            "--connect-timeout", "30", "--speed-limit", "1024", "--speed-time", "60", "--progress-bar",
            "--output", str(partial), url,
        ]
        # Restart curl so every attempt resumes at the bytes saved by the previous one.
        for attempt in range(5):
            result = subprocess.run(command)
            if result.returncode == 0 or (partial.is_file() and partial.stat().st_size == size):
                break
            if attempt == 4:
                result.check_returncode()
            print(f"  连接中断，正在准备续传 {target.name}", flush=True)
            time.sleep(2 ** attempt)
    verify(partial, size, checksum)
    partial.rename(target)


def install_checkpoint(root: Path, checkpoint: Checkpoint, endpoint: str = DEFAULT_HF_ENDPOINT) -> None:
    target = root / checkpoint.directory
    staged = root / f".{checkpoint.directory}.{checkpoint.revision[:12]}.partial"
    with (root / f".{checkpoint.directory}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"该权重已有下载进程：{checkpoint.repo}") from exc
        if target.exists():
            for name, (size, checksum) in checkpoint.files.items():
                verify(target / name, size, checksum)
            print(f"已校验：{target}", flush=True)
            return
        base = f"{endpoint}/{checkpoint.repo}/resolve/{checkpoint.revision}"
        for name, (size, checksum) in checkpoint.files.items():
            download_file(f"{base}/{name}?download=true", staged / name, size, checksum)
        staged.rename(target)
        print(f"下载完成：{target}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=CHECKPOINTS, help="只下载指定模型，默认下载两份")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_ROOT, help="下载目录")
    parser.add_argument("--hf-endpoint", default=DEFAULT_HF_ENDPOINT, help="Hugging Face 或兼容镜像的 HTTPS 地址")
    parser.add_argument("--dry-run", action="store_true", help="显示来源、大小和存放路径")
    args = parser.parse_args()
    endpoint = args.hf_endpoint.rstrip("/")
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment:
        parser.error("--hf-endpoint 需要不带账号、查询参数或片段的 HTTPS 地址")
    root = args.output_dir.expanduser().resolve()
    selected = (CHECKPOINTS[args.model],) if args.model else tuple(CHECKPOINTS.values())
    for checkpoint in selected:
        size = sum(file_size for file_size, _ in checkpoint.files.values())
        print(f"{endpoint}/{checkpoint.repo}@{checkpoint.revision}（{size / 1e9:.2f} GB）", flush=True)
        print(f"  {root / checkpoint.directory}", flush=True)
    if args.dry_run:
        return
    if not shutil.which("curl"):
        parser.error("找不到 curl")
    root.mkdir(parents=True, exist_ok=True)
    for checkpoint in selected:
        install_checkpoint(root, checkpoint, endpoint)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("下载已中断，重新运行相同命令可续传。") from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"下载失败，curl 退出码 {exc.returncode}。重新运行相同命令可续传。") from exc
    except (OSError, ValueError) as exc:
        raise SystemExit(f"权重下载失败：{exc}") from exc

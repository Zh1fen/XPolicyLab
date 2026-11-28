"""资产安装的完整性与发布边界；不访问网络、不下载仿真资产。"""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from XPolicyLab.scripts import download_libero_plus_assets as assets


class AssetInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "assets.zip"
        self.destination = self.root / "assets"

    def complete_archive(self, prefix=""):
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name in assets.REQUIRED:
                archive.writestr(prefix + "assets/" + name + ("/" if "." not in name else ""), b"")

    def test_checksum_rejects_incomplete_or_changed_download(self):
        self.archive.write_bytes(b"unfinished download")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            assets.verify_archive(self.archive)
        with patch.object(assets, "SHA256", hashlib.sha256(self.archive.read_bytes()).hexdigest()):
            assets.verify_archive(self.archive)

    def test_complete_archive_is_published_with_provenance(self):
        self.complete_archive()
        assets.extract_assets(self.archive, self.destination)
        self.assertTrue(all((self.destination / name).exists() for name in assets.REQUIRED))
        self.assertIn(assets.SHA256, (self.destination / ".robolab-assets.json").read_text())
        self.assertFalse(list(self.root.glob(".assets-extract-*")))

    def test_incomplete_archive_is_not_published(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("assets/textures/", b"")
        with self.assertRaisesRegex(ValueError, "不完整"):
            assets.extract_assets(self.archive, self.destination)
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob(".assets-extract-*")))

    def test_official_nested_layout_is_flattened_and_file_bytes_preserved(self):
        prefix = "inspire/hdd/project/embodied-multimodality/public/syfei/libero_new/release/dataset/LIBERO-plus-0/"
        self.complete_archive(prefix)
        with zipfile.ZipFile(self.archive, "a") as archive:
            archive.writestr(prefix + "assets/textures/example.png", b"sample image bytes")
        assets.extract_assets(self.archive, self.destination)
        self.assertEqual((self.destination / "textures/example.png").read_bytes(), b"sample image bytes")
        self.assertFalse((self.root / "inspire").exists())

    def test_multiple_asset_roots_are_rejected(self):
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr("one/assets/", b"")
            archive.writestr("two/assets/", b"")
        with self.assertRaisesRegex(ValueError, "唯一"):
            assets.extract_assets(self.archive, self.destination)
        self.assertFalse(self.destination.exists())

    def test_existing_assets_are_not_overwritten(self):
        self.complete_archive()
        self.destination.mkdir()
        original = self.destination / "keep.txt"
        original.write_text("existing assets")
        with self.assertRaisesRegex(ValueError, "未覆盖"):
            assets.extract_assets(self.archive, self.destination)
        self.assertEqual(original.read_text(), "existing assets")

    def test_archive_cannot_escape_destination(self):
        for path in ("assets/../../outside.txt", "/outside.txt", "assets\\outside.txt"):
            with self.subTest(path=path):
                with zipfile.ZipFile(self.archive, "w") as archive:
                    archive.writestr(path, "invalid")
                with self.assertRaisesRegex(ValueError, "无效路径"):
                    assets.extract_assets(self.archive, self.destination)
                self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()

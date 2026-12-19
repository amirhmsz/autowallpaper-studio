"""Unit and integration tests for autowallpaper CLI and autowallpaper_studio.backend."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from autowallpaper import cli
from autowallpaper_studio import backend


def make_test_image(path: Path, size: tuple[int, int] = (1920, 1080), fmt: str = "PNG") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, color=(42, 99, 180))
    # Add slightly varied pixels so PNG/JPEG exceeds 1024-byte minimum size check
    for x in range(0, size[0], 32):
        for y in range(0, size[1], 32):
            im.putpixel((x, y), ((x * 7) % 255, (y * 11) % 255, ((x + y) * 3) % 255))
    im.save(path, format=fmt)


class TestCliAndBackend(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.wdir = self.root / "Wallpapers"
        self.cfg_dir = self.root / "config" / "autowallpaper"
        self.state_dir = self.root / "state" / "autowallpaper"
        self.cache_dir = self.root / "cache" / "autowallpaper-studio" / "thumbs"
        self.cfg_path = self.cfg_dir / "config.json"
        self.state_path = self.state_dir / "state.json"

        self.patches = [
            mock.patch.object(cli, "CONFIG_DIR", self.cfg_dir),
            mock.patch.object(cli, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(cli, "STATE_DIR", self.state_dir),
            mock.patch.object(cli, "STATE_PATH", self.state_path),
            mock.patch.object(cli, "LOCK_PATH", self.state_dir / "autowallpaper.lock"),
            mock.patch.object(cli, "LOG_PATH", self.state_dir / "autowallpaper.log"),
            mock.patch.object(cli, "PID_PATH", self.state_dir / "daemon.pid"),
            mock.patch.object(backend, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(backend, "STATE_PATH", self.state_path),
            mock.patch.object(backend, "LOG_PATH", self.state_dir / "autowallpaper.log"),
            mock.patch.object(backend, "THUMB_CACHE_DIR", self.cache_dir),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_invalid_and_corrupt_config_fallback(self) -> None:
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.cfg_path.write_text("{not valid json", encoding="utf-8")
        cfg = cli.load_config()
        self.assertEqual(cfg["interval_minutes"], 10)

        self.cfg_path.write_text("[]", encoding="utf-8")
        cfg = cli.load_config()
        self.assertEqual(cfg["interval_minutes"], 10)

        self.cfg_path.write_text(
            json.dumps({
                "interval_minutes": -5,
                "enabled_categories": ["Anime", "../etc", "a/b", "Nature"],
            }),
            encoding="utf-8",
        )
        cfg = cli.load_config()
        self.assertEqual(cfg["interval_minutes"], 10)
        self.assertEqual(cfg["enabled_categories"], ["Anime", "Nature"])

    def test_state_loading_and_saving(self) -> None:
        st = cli.load_state()
        self.assertIsNone(st["last_wallpaper"])
        cli.save_state({"last_wallpaper": "/tmp/a.png", "last_changed_at": 123.5})
        self.assertEqual(cli.load_state()["last_wallpaper"], "/tmp/a.png")

        self.state_path.write_text("null", encoding="utf-8")
        self.assertIsNone(cli.load_state()["last_wallpaper"])
        self.assertIsNone(backend.load_state()["last_wallpaper"])

    def test_image_scanning_validation_and_thumbnails(self) -> None:
        anime_img = self.wdir / "Anime" / "scene.png"
        nature_img = self.wdir / "Nature" / "sub" / "lake.jpg"
        make_test_image(anime_img, (1920, 1080), "PNG")
        make_test_image(nature_img, (1920, 1080), "JPEG")

        # Hidden, tiny, and corrupt files must be ignored
        hidden = self.wdir / "Anime" / ".tmp.png"
        make_test_image(hidden, (1920, 1080), "PNG")
        tiny = self.wdir / "Anime" / "tiny.png"
        tiny.write_bytes(b"123")
        corrupt = self.wdir / "Nature" / "corrupt.jpg"
        corrupt.write_bytes(b"not-a-jpeg" * 200)

        items, counts = backend.scan_wallpapers(self.wdir)
        self.assertEqual(len(items), 2)
        self.assertEqual(counts["Anime"], 1)
        self.assertEqual(counts["Nature"], 1)
        self.assertEqual(counts["Ocean"], 0)

        t1 = backend.get_or_create_disk_thumb(anime_img)
        t2 = backend.get_or_create_disk_thumb(nature_img)
        self.assertIsNotNone(t1)
        self.assertIsNotNone(t2)
        self.assertTrue(t1.exists())
        self.assertTrue(t2.exists())
        # Cache hit returns identical path
        self.assertEqual(t1, backend.get_or_create_disk_thumb(anime_img))

    def test_category_traversal_prevention_and_snapshot_cache(self) -> None:
        make_test_image(self.wdir / "Anime" / "ok.png", (1920, 1080), "PNG")
        outside = self.root / "outside.png"
        make_test_image(outside, (1920, 1080), "PNG")

        cfg = {
            "wallpaper_dir": str(self.wdir),
            "enabled_categories": ["Anime", "../"],
        }
        pool = cli.collect_wallpapers(cfg)
        self.assertEqual([p.name for p in pool], ["ok.png"])

        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.cfg_path.write_text(json.dumps({"wallpaper_dir": str(self.wdir)}), encoding="utf-8")
        with mock.patch.object(backend, "query_service_state", return_value=("active", "enabled")):
            snap1, cache1 = backend.build_snapshot()
            self.assertEqual(len(snap1.wallpapers), 1)

            # Adding nested subdir invalidates mtime cache
            make_test_image(self.wdir / "Nature" / "nested" / "new.jpg", (1920, 1080), "JPEG")
            snap2, _ = backend.build_snapshot(cache1)
            self.assertEqual(len(snap2.wallpapers), 2)

    def test_desktop_detection(self) -> None:
        self.assertEqual(cli.detect_desktop_environment({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}), "gnome")
        self.assertEqual(cli.detect_desktop_environment({"XDG_CURRENT_DESKTOP": "KDE"}), "kde")
        self.assertEqual(cli.detect_desktop_environment({"XDG_CURRENT_DESKTOP": "XFCE"}), "xfce")
        self.assertEqual(cli.detect_desktop_environment({"XDG_CURRENT_DESKTOP": "Hyprland"}), "hyprland")
        self.assertEqual(cli.detect_desktop_environment({"SWAYSOCK": "/tmp/sway.sock"}), "sway")

    def test_cli_isolated_subprocess(self) -> None:
        env = {
            "HOME": str(self.root / "cli_home"),
            "XDG_CONFIG_HOME": str(self.root / "cli_cfg"),
            "XDG_STATE_HOME": str(self.root / "cli_state"),
            "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
            "XDG_SESSION_TYPE": "wayland",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent),
        }
        Path(env["HOME"], "Pictures", "AutoWallpapers", "Anime").mkdir(parents=True, exist_ok=True)
        run = lambda *a: subprocess.run(
            [sys.executable, "-m", "autowallpaper.cli", *a],
            env=env, capture_output=True, text=True, timeout=10
        )

        r = run("detect")
        self.assertEqual(r.returncode, 0)
        self.assertIn("desktop=gnome", r.stdout)

        r = run("interval", "15")
        self.assertEqual(r.returncode, 0)
        r_bad = run("interval", "0")
        self.assertNotEqual(r_bad.returncode, 0)

        r = run("pause")
        self.assertEqual(r.returncode, 0)
        r = run("resume")
        self.assertEqual(r.returncode, 0)

        r_cat = run("categories", "--disable", "Anime")
        self.assertEqual(r_cat.returncode, 0)
        r_cat_bad = run("categories", "--enable", "../evil")
        self.assertNotEqual(r_cat_bad.returncode, 0)

        r_set_missing = run("set", str(self.root / "does_not_exist.png"))
        self.assertNotEqual(r_set_missing.returncode, 0)


if __name__ == "__main__":
    unittest.main()

"""Isolated GUI smoke and lifecycle tests for AutoWallpaper Studio."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image
from PySide6.QtWidgets import QApplication

from autowallpaper_studio import backend
from autowallpaper_studio.app import find_icon_path
from autowallpaper_studio.main_window import MainWindow
from autowallpaper_studio.theme import DARK_QSS
from autowallpaper_studio.widgets import PreviewDialog


def make_img(path: Path, size: tuple[int, int] = (1280, 720)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", size, color=(20, 40, 80))
    for x in range(0, size[0], 24):
        for y in range(0, size[1], 24):
            im.putpixel((x, y), ((x * 5) % 255, (y * 9) % 255, 160))
    im.save(path, format="PNG")


class TestGuiIsolated(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(DARK_QSS)

    def test_gui_startup_navigation_preview_and_shutdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wdir = root / "Pictures" / "AutoWallpapers"
            cfg_dir = root / "config" / "autowallpaper"
            state_dir = root / "state" / "autowallpaper"
            cache_dir = root / "cache" / "autowallpaper-studio" / "thumbs"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            state_dir.mkdir(parents=True, exist_ok=True)

            img1 = wdir / "Anime" / "demo1.png"
            img2 = wdir / "Nature" / "demo2.png"
            make_img(img1)
            make_img(img2)

            cfg_path = cfg_dir / "config.json"
            state_path = state_dir / "state.json"
            cfg_path.write_text(
                json.dumps({
                    "wallpaper_dir": str(wdir),
                    "interval_minutes": 10,
                    "enabled_categories": ["Anime", "Nature"],
                    "paused": False,
                }),
                encoding="utf-8",
            )
            state_path.write_text(
                json.dumps({"last_wallpaper": str(img1), "last_changed_at": time.time()}),
                encoding="utf-8",
            )

            with (
                mock.patch.object(backend, "CONFIG_PATH", cfg_path),
                mock.patch.object(backend, "STATE_PATH", state_path),
                mock.patch.object(backend, "LOG_PATH", state_dir / "autowallpaper.log"),
                mock.patch.object(backend, "THUMB_CACHE_DIR", cache_dir),
                mock.patch.object(backend, "query_service_state", return_value=("active", "enabled")),
            ):
                win = MainWindow(icon_path=find_icon_path())
                win.show()

                deadline = time.time() + 8.0
                while time.time() < deadline:
                    self.app.processEvents()
                    if win.snapshot is not None and len(win.thumb_cache) == 2:
                        break
                    time.sleep(0.02)

                self.assertIsNotNone(win.snapshot)
                self.assertEqual(len(win.snapshot.wallpapers), 2)
                self.assertEqual(len(win.thumb_cache), 2)
                self.assertEqual(win.cat_grid.count(), 2)

                for idx in (0, 1, 2, 3):
                    win.switch_page(idx)
                    self.app.processEvents()

                # Open PreviewDialog and close immediately to verify safe worker teardown
                dlg = PreviewDialog(win.snapshot.wallpapers[0], win)
                dlg.show()
                self.app.processEvents()
                dlg.reject()
                self.app.processEvents()

                win.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()

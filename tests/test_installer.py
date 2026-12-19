"""Isolated tests for install.sh, uninstall.sh, desktop entry, and systemd unit."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestInstallerAndPackaging(unittest.TestCase):
    def test_shell_syntax_and_desktop_entry(self) -> None:
        for script in ("install.sh", "uninstall.sh"):
            r = subprocess.run(["bash", "-n", str(REPO_ROOT / script)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

        if shutil.which("desktop-file-validate"):
            r = subprocess.run(
                ["desktop-file-validate", str(REPO_ROOT / "assets" / "autowallpaper-studio.desktop")],
                capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fresh_install_upgrade_and_uninstall_preserve_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            cfg = root / "config"
            data = root / "data"
            cache = root / "cache"
            state = root / "state"
            mockbin = root / "mockbin"
            for d in (home, cfg, data, cache, state, mockbin):
                d.mkdir(parents=True, exist_ok=True)

            mock_systemctl = mockbin / "systemctl"
            mock_systemctl.write_text(
                "#!/usr/bin/env bash\n"
                "if [ \"${2:-}\" = \"is-active\" ]; then echo active; fi\n"
                "if [ \"${2:-}\" = \"is-enabled\" ]; then echo enabled; fi\n"
                "exit 0\n",
                encoding="utf-8",
            )
            mock_systemctl.chmod(0o755)

            env = {
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(cfg),
                "XDG_DATA_HOME": str(data),
                "XDG_CACHE_HOME": str(cache),
                "XDG_STATE_HOME": str(state),
                "PATH": f"{mockbin}:/usr/local/bin:/usr/bin:/bin",
            }

            # 1. Fresh install
            r1 = subprocess.run(
                ["bash", str(REPO_ROOT / "install.sh")],
                env=env, capture_output=True, text=True, timeout=60
            )
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            self.assertTrue((home / ".local" / "bin" / "autowallpaper").is_file())
            self.assertTrue((home / ".local" / "bin" / "autowallpaper-studio").is_file())
            self.assertTrue((data / "applications" / "autowallpaper-studio.desktop").is_file())
            self.assertTrue((data / "icons" / "hicolor" / "scalable" / "apps" / "autowallpaper-studio.svg").is_file())
            self.assertTrue((cfg / "systemd" / "user" / "autowallpaper.service").is_file())
            self.assertTrue((cfg / "autowallpaper" / "config.json").is_file())

            # 2. Customize config & add user wallpaper + unrelated file in app data dir
            custom_cfg = cfg / "autowallpaper" / "config.json"
            custom_cfg.write_text('{"interval_minutes": 30}\n', encoding="utf-8")
            user_wp = home / "Pictures" / "AutoWallpapers" / "Anime" / "personal.png"
            user_wp.write_bytes(b"personal-wallpaper")
            unrelated = data / "autowallpaper-studio" / "user-note.txt"
            unrelated.write_text("do not delete me", encoding="utf-8")

            # 3. Reinstall / upgrade must preserve config, wallpapers, and unrelated files
            r2 = subprocess.run(
                ["bash", str(REPO_ROOT / "install.sh")],
                env=env, capture_output=True, text=True, timeout=60
            )
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertIn("30", custom_cfg.read_text(encoding="utf-8"))
            self.assertTrue(user_wp.exists())
            self.assertTrue(unrelated.exists())

            # 4. Uninstall non-interactively (stdin=DEVNULL keeps config, wallpapers, and unrelated files)
            r3 = subprocess.run(
                ["bash", str(REPO_ROOT / "uninstall.sh")],
                env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30
            )
            self.assertEqual(r3.returncode, 0, r3.stdout + r3.stderr)
            self.assertFalse((home / ".local" / "bin" / "autowallpaper").exists())
            self.assertFalse((home / ".local" / "bin" / "autowallpaper-studio").exists())
            self.assertFalse((data / "applications" / "autowallpaper-studio.desktop").exists())
            self.assertFalse((cfg / "systemd" / "user" / "autowallpaper.service").exists())
            self.assertTrue(custom_cfg.exists())
            self.assertTrue(user_wp.exists())
            self.assertTrue(unrelated.exists())

            # 5. Uninstall with --remove-config removes config & state, still preserves wallpapers
            r4 = subprocess.run(
                ["bash", str(REPO_ROOT / "uninstall.sh"), "--remove-config"],
                env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30
            )
            self.assertEqual(r4.returncode, 0, r4.stdout + r4.stderr)
            self.assertFalse(custom_cfg.exists())
            self.assertTrue(user_wp.exists())
            self.assertTrue(unrelated.exists())


if __name__ == "__main__":
    unittest.main()

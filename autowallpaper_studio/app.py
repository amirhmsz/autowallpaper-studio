"""Entrypoint for AutoWallpaper Studio."""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .main_window import MainWindow
from .theme import DARK_QSS


def find_icon_path() -> Path | None:
    candidates = [
        Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        / "icons" / "hicolor" / "scalable" / "apps" / "autowallpaper-studio.svg",
        Path(__file__).resolve().parent.parent / "assets" / "autowallpaper-studio.svg",
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName("AutoWallpaper Studio")
    app.setApplicationDisplayName("AutoWallpaper Studio")
    app.setDesktopFileName("autowallpaper-studio")
    app.setStyleSheet(DARK_QSS)

    icon_path = find_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    win = MainWindow(icon_path=icon_path)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

"""Portable backend bridge to the autowallpaper CLI, config, state, and systemd service."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from PIL import Image
from PySide6.QtGui import QImageReader

CONFIG_PATH = (
    Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    / "autowallpaper"
    / "config.json"
)
STATE_PATH = (
    Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
    / "autowallpaper"
    / "state.json"
)
LOG_PATH = (
    Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state"))
    / "autowallpaper"
    / "autowallpaper.log"
)
THUMB_CACHE_DIR = (
    Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
    / "autowallpaper-studio"
    / "thumbs"
)
SERVICE_NAME = "autowallpaper.service"
VALID_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
KNOWN_CATEGORIES = [
    "Anime", "Nature", "Ocean", "Sunsets", "Cars", "Minimalist", "Space", "Misc"
]


@dataclass(frozen=True)
class WallpaperItem:
    path: Path
    filename: str
    category: str
    width: int
    height: int
    size_bytes: int
    mtime_ns: int

    @property
    def resolution_text(self) -> str:
        if self.width > 0 and self.height > 0:
            return f"{self.width} × {self.height}"
        return "Unknown"

    @property
    def size_text(self) -> str:
        mb = self.size_bytes / (1024 * 1024)
        if mb >= 1.0:
            return f"{mb:.1f} MB"
        return f"{self.size_bytes // 1024} KB"


@dataclass
class AppSnapshot:
    wallpaper_dir: Path
    interval_minutes: float
    enabled_categories: list[str]
    paused: bool
    last_wallpaper: Path | None
    last_changed_at: float
    service_active: str
    service_enabled: str
    wallpapers: list[WallpaperItem]
    category_counts: dict[str, int]


def find_autowallpaper_cmd() -> list[str]:
    """Locate the autowallpaper CLI portably across venv, ~/.local/bin, or module mode."""
    in_path = shutil.which("autowallpaper")
    if in_path:
        return [in_path]
    sibling = Path(sys.executable).parent / "autowallpaper"
    if sibling.is_file() and os.access(sibling, os.X_OK):
        return [str(sibling)]
    local_bin = Path.home() / ".local" / "bin" / "autowallpaper"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return [str(local_bin)]
    return [sys.executable, "-m", "autowallpaper.cli"]


def run_cli(args: list[str], timeout: int = 12) -> tuple[bool, str]:
    """Execute the autowallpaper CLI command with strict timeout."""
    cmd = [*find_autowallpaper_cmd(), *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        output = (proc.stdout or proc.stderr).strip()
        if proc.returncode != 0:
            return False, output or f"Command exited with code {proc.returncode}"
        return True, output
    except subprocess.TimeoutExpired:
        return False, f"Command timed out after {timeout}s: {' '.join(args)}"
    except Exception as exc:
        return False, str(exc)


def run_systemctl(args: list[str], timeout: int = 10) -> tuple[bool, str]:
    """Run systemctl --user for autowallpaper.service."""
    try:
        proc = subprocess.run(
            ["systemctl", "--user", *args, SERVICE_NAME],
            capture_output=True, text=True, timeout=timeout
        )
        output = (proc.stdout or proc.stderr).strip()
        if proc.returncode != 0:
            return False, output or f"systemctl exited with code {proc.returncode}"
        return True, output
    except subprocess.TimeoutExpired:
        return False, f"systemctl timed out after {timeout}s"
    except Exception as exc:
        return False, str(exc)


def query_service_state() -> tuple[str, str]:
    """Return (active_state, enabled_state) for autowallpaper.service."""
    try:
        act = subprocess.run(
            ["systemctl", "--user", "is-active", SERVICE_NAME],
            capture_output=True, text=True, timeout=4
        ).stdout.strip() or "inactive"
    except Exception:
        act = "unknown"

    try:
        ena = subprocess.run(
            ["systemctl", "--user", "is-enabled", SERVICE_NAME],
            capture_output=True, text=True, timeout=4
        ).stdout.strip() or "disabled"
    except Exception:
        ena = "unknown"
    return act, ena


def load_config() -> dict:
    default_cfg = {
        "wallpaper_dir": str(Path.home() / "Pictures" / "AutoWallpapers"),
        "interval_minutes": 10,
        "enabled_categories": list(KNOWN_CATEGORIES),
        "paused": False,
    }
    if not CONFIG_PATH.exists():
        return default_cfg
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                default_cfg.update(data)
    except Exception:
        pass
    return default_cfg


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {"last_wallpaper": None, "last_changed_at": 0.0}
    try:
        with STATE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"last_wallpaper": None, "last_changed_at": 0.0}


def probe_image(path: Path, category: str) -> WallpaperItem | None:
    """Validate local image file and read dimensions from headers without full decode."""
    try:
        st = path.stat()
        if st.st_size < 1024:
            return None
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        if not reader.canRead():
            return None
        sz = reader.size()
        w, h = (sz.width(), sz.height()) if sz.isValid() else (0, 0)
        return WallpaperItem(
            path=path.resolve(),
            filename=path.name,
            category=category,
            width=w,
            height=h,
            size_bytes=st.st_size,
            mtime_ns=st.st_mtime_ns,
        )
    except Exception:
        return None


def get_or_create_disk_thumb(path: Path, max_w: int = 360, max_h: int = 202) -> Path | None:
    """Generate and cache a small JPEG thumbnail on disk to avoid repeated 4K/8K decoding."""
    tmp_path: Path | None = None
    try:
        THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        st = path.stat()
        key = f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}|{max_w}x{max_h}"
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
        thumb_path = THUMB_CACHE_DIR / f"{digest}.jpg"
        if thumb_path.exists() and thumb_path.stat().st_size > 0:
            return thumb_path

        tmp_path = THUMB_CACHE_DIR / f".{digest}.{os.getpid()}.{threading.get_ident()}.tmp.jpg"
        with Image.open(path) as im:
            if im.format == "JPEG":
                im.draft("RGB", (max_w * 2, max_h * 2))
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            im.save(tmp_path, format="JPEG", quality=86, optimize=True)
        os.replace(tmp_path, thumb_path)
        return thumb_path
    except Exception:
        return None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def scan_wallpapers(wallpaper_dir: Path) -> tuple[list[WallpaperItem], dict[str, int]]:
    """Scan wallpaper_dir for valid local images grouped by category."""
    items: list[WallpaperItem] = []
    counts: dict[str, int] = {cat: 0 for cat in KNOWN_CATEGORIES}

    if not wallpaper_dir.is_dir():
        return items, counts

    base_resolved = wallpaper_dir.resolve()
    for entry in sorted(wallpaper_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        cat = entry.name
        counts.setdefault(cat, 0)
        for p in sorted(entry.rglob("*")):
            try:
                if (
                    p.is_file()
                    and not p.name.startswith(".")
                    and p.suffix.lower() in VALID_EXTENSIONS
                    and p.resolve().is_relative_to(base_resolved)
                ):
                    item = probe_image(p, cat)
                    if item is not None:
                        items.append(item)
                        counts[cat] = counts.get(cat, 0) + 1
            except OSError:
                continue
    return items, counts


def build_snapshot(
    cached_wallpapers: tuple[Path, dict[str, int], list[WallpaperItem], dict[str, int]] | None = None
) -> tuple[AppSnapshot, tuple[Path, dict[str, int], list[WallpaperItem], dict[str, int]]]:
    """Build AppSnapshot, reusing cached wallpaper metadata when folder mtimes are unchanged."""
    cfg = load_config()
    state = load_state()
    wdir = Path(cfg.get("wallpaper_dir", str(Path.home() / "Pictures" / "AutoWallpapers"))).expanduser()

    dir_mtimes: dict[str, int] = {}
    if wdir.is_dir():
        dir_mtimes["."] = wdir.stat().st_mtime_ns
        for sub in wdir.rglob("*"):
            try:
                if sub.is_dir() and not any(part.startswith(".") for part in sub.relative_to(wdir).parts):
                    dir_mtimes[str(sub.relative_to(wdir))] = sub.stat().st_mtime_ns
            except OSError:
                continue

    if (
        cached_wallpapers is not None
        and cached_wallpapers[0] == wdir
        and cached_wallpapers[1] == dir_mtimes
    ):
        items, counts = cached_wallpapers[2], cached_wallpapers[3]
    else:
        items, counts = scan_wallpapers(wdir)

    new_cache = (wdir, dir_mtimes, items, counts)
    act, ena = query_service_state()

    last_raw = state.get("last_wallpaper")
    last_path = Path(last_raw).resolve() if last_raw else None

    snap = AppSnapshot(
        wallpaper_dir=wdir,
        interval_minutes=float(cfg.get("interval_minutes", 10)),
        enabled_categories=list(cfg.get("enabled_categories") or []),
        paused=bool(cfg.get("paused", False)),
        last_wallpaper=last_path,
        last_changed_at=float(state.get("last_changed_at") or 0.0),
        service_active=act,
        service_enabled=ena,
        wallpapers=items,
        category_counts=counts,
    )
    return snap, new_cache


def open_in_file_manager(path: Path) -> tuple[bool, str]:
    """Highlight file in default File Manager (DBus FileManager1) or open folder as fallback."""
    target = path.resolve()
    if not target.exists():
        return False, f"Path does not exist: {target}"
    try:
        if target.is_file():
            res = subprocess.run(
                [
                    "dbus-send", "--session", "--dest=org.freedesktop.FileManager1",
                    "--type=method_call", "/org/freedesktop/FileManager1",
                    "org.freedesktop.FileManager1.ShowItems",
                    f"array:string:{target.as_uri()}", "string:"
                ],
                capture_output=True, text=True, timeout=5
            )
            if res.returncode == 0:
                return True, f"Opened {target.parent}"
            folder = target.parent
        else:
            folder = target
        res2 = subprocess.run(["xdg-open", str(folder)], capture_output=True, text=True, timeout=5)
        if res2.returncode == 0:
            return True, f"Opened {folder}"
        return False, (res2.stderr or res2.stdout or "Failed to open folder").strip()
    except Exception as exc:
        return False, str(exc)


def read_recent_logs(max_lines: int = 80) -> str:
    if not LOG_PATH.exists():
        return "No log entries yet."
    try:
        lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]) if lines else "Log file is empty."
    except Exception as exc:
        return f"Unable to read log file: {exc}"

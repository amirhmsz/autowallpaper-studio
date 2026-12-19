#!/usr/bin/env python3
"""Automated Dynamic Wallpaper Manager for Ubuntu/Linux desktops."""

import argparse
import fcntl
import json
import logging
import math
import os
import random
import shutil
import signal
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from PIL import Image

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "autowallpaper"
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")) / "autowallpaper"
STATE_PATH = STATE_DIR / "state.json"
LOCK_PATH = STATE_DIR / "autowallpaper.lock"
LOG_PATH = STATE_DIR / "autowallpaper.log"
PID_PATH = STATE_DIR / "daemon.pid"

VALID_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
DEFAULT_CATEGORIES = [
    "Anime", "Nature", "Ocean", "Sunsets", "Cars", "Minimalist", "Space", "Misc"
]

DEFAULT_CONFIG = {
    "wallpaper_dir": str(Path.home() / "Pictures" / "AutoWallpapers"),
    "interval_minutes": 10,
    "enabled_categories": DEFAULT_CATEGORIES,
    "picture_options": "zoom",
    "change_on_start": True,
    "paused": False,
}


def setup_logging(verbose: bool = False) -> logging.Logger:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("autowallpaper")
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    if verbose or sys.stderr.isatty():
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        logger.addHandler(stream_handler)
    return logger


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        atomic_write_json(CONFIG_PATH, DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        return dict(DEFAULT_CONFIG)
    if not isinstance(cfg, dict):
        return dict(DEFAULT_CONFIG)
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    if (
        not isinstance(merged.get("interval_minutes"), (int, float))
        or isinstance(merged.get("interval_minutes"), bool)
        or not math.isfinite(merged["interval_minutes"])
        or merged["interval_minutes"] <= 0
    ):
        merged["interval_minutes"] = 10
    if not isinstance(merged.get("enabled_categories"), list):
        merged["enabled_categories"] = list(DEFAULT_CATEGORIES)
    else:
        merged["enabled_categories"] = [
            c for c in merged["enabled_categories"]
            if isinstance(c, str) and _is_safe_category_name(c)
        ]
    return merged


def save_config(cfg: dict) -> None:
    atomic_write_json(CONFIG_PATH, cfg)


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {"last_wallpaper": None, "last_changed_at": 0.0, "recent_history": []}
    try:
        with STATE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"last_wallpaper": None, "last_changed_at": 0.0, "recent_history": []}


def save_state(state: dict) -> None:
    atomic_write_json(STATE_PATH, state)


def get_session_env() -> dict[str, str]:
    """Gather desktop session environment variables, falling back to systemd user env."""
    env = dict(os.environ)
    needed = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION",
              "XDG_SESSION_TYPE", "DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")
    if any(not env.get(k) for k in ("XDG_CURRENT_DESKTOP", "DBUS_SESSION_BUS_ADDRESS")):
        try:
            res = subprocess.run(
                ["systemctl", "--user", "show-environment"],
                capture_output=True, text=True, timeout=5
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if k in needed and not env.get(k):
                            env[k] = v
        except Exception:
            pass
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        uid = os.getuid()
        bus = f"/run/user/{uid}/bus"
        if os.path.exists(bus):
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def detect_desktop_environment(env: dict[str, str] | None = None) -> str:
    """Detect active Linux desktop environment."""
    if env is None:
        env = get_session_env()
    tokens = " ".join([
        env.get("XDG_CURRENT_DESKTOP", ""),
        env.get("XDG_SESSION_DESKTOP", ""),
        env.get("DESKTOP_SESSION", ""),
    ]).lower()

    if "cinnamon" in tokens:
        return "cinnamon"
    if "mate" in tokens:
        return "mate"
    if "xfce" in tokens:
        return "xfce"
    if "kde" in tokens or "plasma" in tokens:
        return "kde"
    if "lxqt" in tokens:
        return "lxqt"
    if "lxde" in tokens:
        return "lxde"
    if "hyprland" in tokens or env.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if "sway" in tokens or env.get("SWAYSOCK"):
        return "sway"
    if any(k in tokens for k in ("gnome", "ubuntu", "unity", "budgie", "pop")):
        return "gnome"

    # Process fallback if environment strings are generic
    for proc_name, de_name in [
        ("gnome-shell", "gnome"),
        ("plasmashell", "kde"),
        ("xfce4-session", "xfce"),
        ("cinnamon", "cinnamon"),
        ("mate-session", "mate"),
        ("sway", "sway"),
        ("Hyprland", "hyprland"),
    ]:
        if subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", proc_name],
                          capture_output=True).returncode == 0:
            return de_name
    return "unknown"


def is_valid_image(path: Path, logger: logging.Logger) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < 1024:
            logger.warning("Skipping tiny/empty image: %s", path)
            return False
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
        return True
    except Exception as exc:
        logger.warning("Skipping corrupted image %s: %s", path, exc)
        return False


def _is_safe_category_name(name: str) -> bool:
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name and Path(name).name == name


def collect_wallpapers(cfg: dict) -> list[Path]:
    base = Path(cfg["wallpaper_dir"]).expanduser().resolve()
    if not base.is_dir():
        return []
    enabled = cfg.get("enabled_categories") or []
    files: list[Path] = []
    if enabled:
        for cat in enabled:
            if not isinstance(cat, str) or not _is_safe_category_name(cat):
                continue
            cat_dir = (base / cat).resolve()
            if cat_dir.is_dir() and cat_dir.is_relative_to(base):
                for p in cat_dir.rglob("*"):
                    if (
                        p.is_file()
                        and not p.name.startswith(".")
                        and p.suffix.lower() in VALID_EXTENSIONS
                        and p.resolve().is_relative_to(base)
                    ):
                        files.append(p)
    else:
        for p in base.rglob("*"):
            if (
                p.is_file()
                and not p.name.startswith(".")
                and p.suffix.lower() in VALID_EXTENSIONS
                and p.resolve().is_relative_to(base)
            ):
                files.append(p)
    return sorted(files)


def apply_wallpaper_backend(image_path: Path, picture_options: str,
                            logger: logging.Logger) -> tuple[bool, str]:
    env = get_session_env()
    de = detect_desktop_environment(env)
    abs_path = str(image_path.resolve())
    uri = image_path.resolve().as_uri()

    def run_cmd(cmd: list[str]) -> tuple[bool, str]:
        try:
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=15)
            if res.returncode != 0:
                return False, (res.stderr or res.stdout).strip()
            return True, res.stdout.strip()
        except subprocess.TimeoutExpired:
            return False, f"Command timed out: {cmd[0]}"
        except FileNotFoundError:
            return False, f"Command not found: {cmd[0]}"
        except Exception as exc:
            return False, str(exc)

    if de == "gnome":
        ok1, err1 = run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-uri", uri])
        ok2, err2 = run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-uri-dark", uri])
        run_cmd(["gsettings", "set", "org.gnome.desktop.background", "picture-options", picture_options])
        if ok1 and ok2:
            return True, f"gnome ({uri})"
        return False, f"gsettings failed: {err1} {err2}".strip()

    if de == "cinnamon":
        ok1, err1 = run_cmd(["gsettings", "set", "org.cinnamon.desktop.background", "picture-uri", uri])
        run_cmd(["gsettings", "set", "org.cinnamon.desktop.background", "picture-options", picture_options])
        return ok1, err1 or f"cinnamon ({uri})"

    if de == "mate":
        ok1, err1 = run_cmd(["gsettings", "set", "org.mate.desktop.background", "picture-filename", abs_path])
        return ok1, err1 or f"mate ({abs_path})"

    if de == "xfce":
        ok, out = run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-l"])
        if not ok:
            return False, f"xfconf-query failed: {out}"
        props = [line.strip() for line in out.splitlines() if line.strip().endswith("last-image")]
        if not props:
            return False, "no xfce4-desktop last-image properties found"
        for prop in props:
            run_cmd(["xfconf-query", "-c", "xfce4-desktop", "-p", prop, "-s", abs_path])
        return True, f"xfce ({len(props)} outputs)"

    if de == "kde":
        if shutil.which("plasma-apply-wallpaperimage"):
            ok, out = run_cmd(["plasma-apply-wallpaperimage", abs_path])
            return ok, out or f"kde ({abs_path})"
        js_uri = json.dumps(uri)
        js = (
            "var allDesktops = desktops();"
            "for (var i = 0; i < allDesktops.length; i++) {"
            "  var d = allDesktops[i];"
            "  d.wallpaperPlugin = 'org.kde.image';"
            "  d.currentConfigGroup = Array('Wallpaper', 'org.kde.image', 'General');"
            f"  d.writeConfig('Image', {js_uri});"
            "}"
        )
        for qdbus_bin in ("qdbus6", "qdbus"):
            if shutil.which(qdbus_bin):
                ok, out = run_cmd([qdbus_bin, "org.kde.plasmashell", "/PlasmaShell",
                                   "org.kde.PlasmaShell.evaluateScript", js])
                return ok, out or f"kde ({qdbus_bin})"
        return False, "no plasma-apply-wallpaperimage or qdbus found"

    if de == "lxqt":
        return run_cmd(["pcmanfm-qt", f"--set-wallpaper={abs_path}"])

    if de == "lxde":
        return run_cmd(["pcmanfm", f"--set-wallpaper={abs_path}"])

    if de == "sway":
        if shutil.which("swww"):
            return run_cmd(["swww", "img", abs_path])
        if shutil.which("swaymsg"):
            return run_cmd(["swaymsg", "output", "*", "bg", abs_path, "fill"])
        return False, "no swww or swaymsg found"

    if de == "hyprland":
        if shutil.which("swww"):
            return run_cmd(["swww", "img", abs_path])
        if shutil.which("hyprctl"):
            run_cmd(["hyprctl", "hyprpaper", "preload", abs_path])
            return run_cmd(["hyprctl", "hyprpaper", "wallpaper", f",{abs_path}"])
        return False, "no swww or hyprctl found"

    # Generic fallback (X11 WMs or unknown)
    if shutil.which("feh"):
        return run_cmd(["feh", "--bg-fill", abs_path])
    if shutil.which("nitrogen"):
        return run_cmd(["nitrogen", "--set-zoom-fill", "--save", abs_path])
    logger.error("Unsupported desktop environment '%s' and no feh/nitrogen fallback", de)
    return False, f"unsupported desktop environment: {de}"


def change_wallpaper(target_path: Path | None = None, logger: logging.Logger | None = None) -> Path | None:
    if logger is None:
        logger = setup_logging()
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    with LOCK_PATH.open("w") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        cfg = load_config()
        state = load_state()

        if target_path is not None:
            candidate = target_path.expanduser().resolve()
            if not is_valid_image(candidate, logger):
                logger.error("Requested wallpaper is invalid or missing: %s", candidate)
                return None
            chosen = candidate
        else:
            pool = collect_wallpapers(cfg)
            if not pool:
                logger.error("No wallpapers found in %s for categories %s",
                             cfg["wallpaper_dir"], cfg["enabled_categories"])
                return None

            last_wp = state.get("last_wallpaper")
            recent = set(state.get("recent_history") or [])
            candidates = [p for p in pool if str(p.resolve()) not in recent and str(p.resolve()) != last_wp]
            if not candidates:
                candidates = [p for p in pool if str(p.resolve()) != last_wp]
            if not candidates:
                candidates = list(pool)

            random.shuffle(candidates)
            chosen = None
            for cand in candidates:
                if is_valid_image(cand, logger):
                    chosen = cand.resolve()
                    break
            if chosen is None:
                logger.error("All %d candidate wallpapers failed validation", len(candidates))
                return None

        ok, detail = apply_wallpaper_backend(chosen, cfg.get("picture_options", "zoom"), logger)
        if not ok:
            logger.error("Failed to set wallpaper %s: %s", chosen, detail)
            return None

        chosen_str = str(chosen)
        history = [h for h in (state.get("recent_history") or []) if h != chosen_str]
        history.append(chosen_str)
        # Keep recent window bounded so all wallpapers rotate fairly
        max_hist = max(1, min(20, len(collect_wallpapers(cfg)) // 2))
        state["last_wallpaper"] = chosen_str
        state["last_changed_at"] = time.time()
        state["recent_history"] = history[-max_hist:]
        save_state(state)
        logger.info("Wallpaper changed -> %s (%s)", chosen, detail)
        return chosen


def signal_daemon(sig: int) -> bool:
    if not PID_PATH.exists():
        return False
    try:
        pid = int(PID_PATH.read_text(encoding="utf-8").strip())
        os.kill(pid, sig)
        return True
    except Exception:
        return False


def run_daemon(logger: logging.Logger) -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")

    wake_event = threading.Event()
    stop_requested = False
    force_next = False

    def on_stop(signum, _frame):
        nonlocal stop_requested
        stop_requested = True
        wake_event.set()

    def on_hup(signum, _frame):
        wake_event.set()

    def on_usr1(signum, _frame):
        nonlocal force_next
        force_next = True
        wake_event.set()

    signal.signal(signal.SIGTERM, on_stop)
    signal.signal(signal.SIGINT, on_stop)
    signal.signal(signal.SIGHUP, on_hup)
    signal.signal(signal.SIGUSR1, on_usr1)

    de = detect_desktop_environment()
    cfg = load_config()
    logger.info("Daemon started (pid=%d, desktop=%s, interval=%s min, paused=%s)",
                os.getpid(), de, cfg["interval_minutes"], cfg["paused"])

    if cfg.get("change_on_start", True) and not cfg.get("paused", False):
        change_wallpaper(logger=logger)

    try:
        while not stop_requested:
            cfg = load_config()
            state = load_state()
            interval_sec = float(cfg["interval_minutes"]) * 60.0

            if force_next:
                force_next = False
                change_wallpaper(logger=logger)
                continue

            if cfg.get("paused", False):
                wake_event.wait(timeout=5.0)
                wake_event.clear()
                continue

            last_ts = float(state.get("last_changed_at") or 0.0)
            elapsed = time.time() - last_ts
            remaining = interval_sec - elapsed
            if remaining <= 0:
                change_wallpaper(logger=logger)
                continue

            # Wake every 5s max so direct config.json edits take effect quickly
            wake_event.wait(timeout=min(remaining, 5.0))
            wake_event.clear()
    finally:
        PID_PATH.unlink(missing_ok=True)
        logger.info("Daemon stopped cleanly")
    return 0


def cmd_status() -> int:
    cfg = load_config()
    state = load_state()
    env = get_session_env()
    de = detect_desktop_environment(env)
    svc = subprocess.run(
        ["systemctl", "--user", "is-active", "autowallpaper.service"],
        capture_output=True, text=True
    )
    svc_state = svc.stdout.strip() or "inactive"
    base = Path(cfg["wallpaper_dir"]).expanduser()

    print(f"Desktop Environment : {de} ({env.get('XDG_SESSION_TYPE', 'unknown')})")
    print(f"Service Status      : {svc_state}")
    print(f"Paused              : {cfg.get('paused', False)}")
    print(f"Interval            : {cfg.get('interval_minutes')} minutes")
    print(f"Wallpaper Directory : {base}")
    print(f"Enabled Categories  : {', '.join(cfg.get('enabled_categories', []))}")
    print(f"Current Wallpaper   : {state.get('last_wallpaper') or 'none'}")
    last_ts = state.get("last_changed_at")
    if last_ts:
        print(f"Last Changed        : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(last_ts))}")

    if base.is_dir():
        print("\nWallpapers by category:")
        total = 0
        for d in sorted(base.iterdir()):
            if d.is_dir():
                cnt = sum(
                    1 for p in d.rglob("*")
                    if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in VALID_EXTENSIONS
                )
                total += cnt
                mark = "enabled" if d.name in cfg.get("enabled_categories", []) else "disabled"
                print(f"  {d.name:<12} {cnt:>4}  [{mark}]")
        print(f"  {'TOTAL':<12} {total:>4}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="autowallpaper",
        description="Automated Dynamic Wallpaper Manager for Ubuntu Desktop"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("next", help="Change wallpaper immediately")
    sub.add_parser("daemon", help="Run background wallpaper rotation daemon")
    sub.add_parser("pause", help="Pause automatic wallpaper rotation")
    sub.add_parser("resume", help="Resume automatic wallpaper rotation")
    sub.add_parser("status", help="Show current status and wallpaper counts")
    sub.add_parser("detect", help="Print detected desktop environment")

    p_int = sub.add_parser("interval", help="Set change interval in minutes (e.g. 10, 15, 30)")
    p_int.add_argument("minutes", type=float, help="Interval in minutes (> 0)")

    p_set = sub.add_parser("set", help="Set a specific image file as wallpaper")
    p_set.add_argument("path", type=Path, help="Path to image file")

    p_cat = sub.add_parser("categories", help="Enable, disable, or list categories")
    p_cat.add_argument("--enable", nargs="+", help="Categories to enable")
    p_cat.add_argument("--disable", nargs="+", help="Categories to disable")
    p_cat.add_argument("--only", nargs="+", help="Use only these categories")

    args = parser.parse_args()
    logger = setup_logging(verbose=args.verbose)

    if args.command in (None, "status"):
        return cmd_status()
    if args.command == "detect":
        env = get_session_env()
        print(f"desktop={detect_desktop_environment(env)} session_type={env.get('XDG_SESSION_TYPE', 'unknown')}")
        return 0
    if args.command == "next":
        res = change_wallpaper(logger=logger)
        if res:
            print(f"Changed wallpaper to: {res}")
            return 0
        print("Failed to change wallpaper; check", LOG_PATH, file=sys.stderr)
        return 1
    if args.command == "set":
        res = change_wallpaper(target_path=args.path, logger=logger)
        if res:
            print(f"Set wallpaper to: {res}")
            return 0
        print("Failed to set wallpaper; check", LOG_PATH, file=sys.stderr)
        return 1
    if args.command == "interval":
        if not math.isfinite(args.minutes) or args.minutes <= 0:
            print("Interval must be a finite number > 0 minutes", file=sys.stderr)
            return 1
        cfg = load_config()
        cfg["interval_minutes"] = int(args.minutes) if float(args.minutes).is_integer() else args.minutes
        save_config(cfg)
        signal_daemon(signal.SIGHUP)
        print(f"Interval updated to {cfg['interval_minutes']} minutes")
        return 0
    if args.command == "pause":
        cfg = load_config()
        cfg["paused"] = True
        save_config(cfg)
        signal_daemon(signal.SIGHUP)
        print("Automatic wallpaper rotation paused")
        return 0
    if args.command == "resume":
        cfg = load_config()
        cfg["paused"] = False
        save_config(cfg)
        signal_daemon(signal.SIGHUP)
        print("Automatic wallpaper rotation resumed")
        return 0
    if args.command == "categories":
        cfg = load_config()
        cats = list(cfg.get("enabled_categories") or [])
        if args.only:
            invalid = [c for c in args.only if not _is_safe_category_name(c)]
            if invalid:
                print(f"Invalid category name(s): {', '.join(invalid)}", file=sys.stderr)
                return 1
            cats = args.only
        if args.enable:
            for c in args.enable:
                if not _is_safe_category_name(c):
                    print(f"Invalid category name: {c}", file=sys.stderr)
                    return 1
                if c not in cats:
                    cats.append(c)
        if args.disable:
            cats = [c for c in cats if c not in set(args.disable)]
        if args.only or args.enable or args.disable:
            cfg["enabled_categories"] = cats
            save_config(cfg)
            signal_daemon(signal.SIGHUP)
            print("Enabled categories:", ", ".join(cats))
        else:
            print("Enabled categories:", ", ".join(cats))
        return 0
    if args.command == "daemon":
        return run_daemon(logger)
    return 0


if __name__ == "__main__":
    sys.exit(main())

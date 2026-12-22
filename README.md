# AutoWallpaper Studio

A lightweight desktop wallpaper rotation engine and dark-themed **PySide6** studio interface for Ubuntu and Linux desktops.

AutoWallpaper Studio pairs a `systemd` user daemon (`autowallpaper`) with a native Qt 6 desktop application (`autowallpaper-studio`) so you can manage your local wallpaper library, categories, rotation intervals, and background service without needing a terminal.

---

## Screenshots

### Dashboard
Live overview of your active wallpaper, resolution and file details, one-click **Next Wallpaper** switching, **Pause / Resume** control, and rotation countdown.

![AutoWallpaper Studio Dashboard](assets/screenshots/dashboard.webp)

### Wallpaper Gallery
Browse your local wallpaper collection with category filter chips, filename search, resolution badges, and one-click wallpaper applying.

![AutoWallpaper Studio Wallpaper Gallery](assets/screenshots/gallery.webp)

### Category Management
Enable or disable wallpaper categories with animated switches, view available image counts, and automatically detect newly added images.

![AutoWallpaper Studio Category Management](assets/screenshots/categories.webp)

### Rotation & Service Settings
Configure preset or custom rotation intervals and start, stop, restart, or toggle login autostart for `autowallpaper.service`.

![AutoWallpaper Studio Rotation & Service Settings](assets/screenshots/settings.webp)

---

## Features

- **Dark Desktop Studio (PySide6 / Qt 6):** Sidebar navigation, high-DPI rounded image previews, animated toggle switches, and non-blocking background workers.
- **Dashboard & Live Countdown:** Displays the active wallpaper preview, filename, category, resolution, file size, one-click **Next Wallpaper**, **Open Location**, **Pause / Resume**, and a live countdown to the next rotation.
- **Fast Local Gallery:** Async disk-cached thumbnails (`~/.cache/autowallpaper-studio/thumbs/`) with category filter chips, filename search, lightbox preview dialog, and one-click wallpaper applying.
- **Smart Category Management:** Enable or disable categories (`Anime`, `Nature`, `Ocean`, `Sunsets`, `Cars`, `Minimalist`, `Space`, `Misc`) with graphical switches. Empty folders are hidden from available toggles until images are added, and new images are detected via `QFileSystemWatcher`.
- **Flexible Rotation Settings:** Preset buttons (`5 min`, `10 min`, `15 min`, `20 min`, `30 min`, `1 hour`) plus custom minute intervals.
- **Systemd User Service Integration:** Start, stop, restart, view recent logs, and toggle login autostart for `autowallpaper.service` from the UI.
- **Desktop Environment Detection:** Detects active sessions for **GNOME / Ubuntu** (updates both `picture-uri` and `picture-uri-dark`), **KDE Plasma**, **XFCE**, **Cinnamon**, **MATE**, **LXQt**, **LXDE**, **Sway**, **Hyprland**, and `feh`/`nitrogen` X11 fallbacks.
- **Safe & Offline:** Validates images with Pillow before applying, avoids consecutive repeats, ignores hidden/partial files, and never downloads files or requires `sudo`.

---

## Requirements

- Ubuntu 22.04 / 24.04 / 26.04 (or another modern Linux desktop with `systemd --user`)
- Python **3.10+**
- Either:
  - `python3-venv` and `python3-pip` (so `install.sh` can create a virtual environment and install dependencies), **or**
  - System packages (`python3-pyside6.qtwidgets`, `python3-pil`) on newer Ubuntu releases
- Desktop wallpaper tool matching your environment (pre-installed on Ubuntu GNOME via `gsettings`)

### Python Dependencies
- [`PySide6`](https://pypi.org/project/PySide6/) (`>= 6.5`)
- [`Pillow`](https://pypi.org/project/Pillow/) (`>= 10.0`)

On a fresh Ubuntu system without `PySide6` installed:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
```

*(On minimal Ubuntu installs, install `libxcb-cursor0` if Qt reports a missing xcb/cursor plugin.)*

---

## Installation

### Option 1: User-Space Installer (Recommended)

No `sudo` required for the application itself:

```bash
git clone https://github.com/amirhmsz/autowallpaper-studio.git
cd autowallpaper-studio
chmod +x install.sh uninstall.sh
./install.sh
```

What `install.sh` does:
1. Uses system `PySide6` and `Pillow` if already installed, or creates a virtual environment at `~/.local/share/autowallpaper-studio/venv` and installs `autowallpaper` and `autowallpaper-studio`.
2. Installs or symlinks `autowallpaper` and `autowallpaper-studio` into `~/.local/bin/`.
3. Creates `~/Pictures/AutoWallpapers/` category subdirectories (preserving any existing files).
4. Creates `~/.config/autowallpaper/config.json` from `config/config.example.json` if not already present (preserving existing configs on upgrades).
5. Installs the SVG icon, `.desktop` launcher (`AutoWallpaper Studio`), and enables `autowallpaper.service` under `systemd --user`.

> Make sure `~/.local/bin` is in your `PATH` (included by Ubuntu's default `~/.profile` after login).

### Option 2: Manual / Virtualenv Install

```bash
git clone https://github.com/amirhmsz/autowallpaper-studio.git
cd autowallpaper-studio
python3 -m venv --system-site-packages .venv
.venv/bin/pip install .
mkdir -p ~/.local/bin
ln -sf "$(pwd)/.venv/bin/autowallpaper" ~/.local/bin/autowallpaper
ln -sf "$(pwd)/.venv/bin/autowallpaper-studio" ~/.local/bin/autowallpaper-studio
```

Create the wallpaper folders, config, desktop launcher, and systemd user service:

```bash
mkdir -p ~/Pictures/AutoWallpapers/{Anime,Nature,Ocean,Sunsets,Cars,Minimalist,Space,Misc}
mkdir -p ~/.config/autowallpaper ~/.config/systemd/user ~/.local/share/applications ~/.local/share/icons/hicolor/scalable/apps
cp -n config/config.example.json ~/.config/autowallpaper/config.json
cp systemd/autowallpaper.service ~/.config/systemd/user/
cp assets/autowallpaper-studio.svg ~/.local/share/icons/hicolor/scalable/apps/
sed "s|^Exec=.*|Exec=$HOME/.local/bin/autowallpaper-studio|" \
    assets/autowallpaper-studio.desktop > ~/.local/share/applications/autowallpaper-studio.desktop
systemctl --user daemon-reload
systemctl --user enable --now autowallpaper.service
```

---

## Usage

### Wallpaper Directory Structure
Place `.jpg`, `.jpeg`, `.png`, `.webp`, or `.bmp` images into any category folder under `~/Pictures/AutoWallpapers/`:

```text
~/Pictures/AutoWallpapers/
├── Anime/
├── Nature/
├── Ocean/
├── Sunsets/
├── Cars/
├── Minimalist/
├── Space/
└── Misc/
```

### Launching the GUI
- Open **AutoWallpaper Studio** from the Ubuntu Applications menu, **or**
- Run from terminal:
  ```bash
  autowallpaper-studio
  ```

### CLI Commands (`autowallpaper`)
```bash
autowallpaper status                      # Show desktop, service, and category counts
autowallpaper next                        # Switch to a random wallpaper immediately
autowallpaper set /path/to/image.jpg      # Apply a specific image
autowallpaper interval 15                 # Change rotation interval (minutes)
autowallpaper pause                       # Pause automatic rotation
autowallpaper resume                      # Resume automatic rotation
autowallpaper categories --disable Misc   # Disable a category
autowallpaper categories --enable Misc    # Enable a category
autowallpaper detect                      # Print detected desktop environment
```

---

## Configuration

Configuration is stored at `~/.config/autowallpaper/config.json` (respecting `XDG_CONFIG_HOME`):

```json
{
  "wallpaper_dir": "~/Pictures/AutoWallpapers",
  "interval_minutes": 10,
  "enabled_categories": ["Anime", "Nature", "Ocean", "Sunsets", "Cars", "Minimalist", "Space", "Misc"],
  "picture_options": "zoom",
  "change_on_start": true,
  "paused": false
}
```

Runtime state and logs are stored under `~/.local/state/autowallpaper/` (`state.json` and rotating `autowallpaper.log`).

---

## Automatic Wallpaper Changing & `systemd` Service

The background daemon runs via the user unit `autowallpaper.service` (`~/.config/systemd/user/autowallpaper.service`), bound to `graphical-session.target`:

```bash
systemctl --user status autowallpaper.service
systemctl --user restart autowallpaper.service
journalctl --user -u autowallpaper.service -n 30 --no-pager
```

Each rotation selects a random valid image from enabled categories while avoiding consecutive repeats and keeping a bounded recent history in `state.json`. Changes made via the GUI or CLI signal the daemon (`SIGHUP`) to reload immediately.

---

## Uninstallation

```bash
./uninstall.sh
```

- By default, `./uninstall.sh` removes installed executables, desktop launcher, SVG icon, systemd unit, application files, and thumbnail cache while **preserving your wallpapers (`~/Pictures/AutoWallpapers/`) and configuration (`~/.config/autowallpaper/`)**.
- When run interactively, it prompts before optionally removing configuration and logs; pass `--keep-config` or `--remove-config` for non-interactive behavior.

---

## Troubleshooting

- **Command not found (`autowallpaper` / `autowallpaper-studio`):** Ensure `~/.local/bin` is in `PATH` (`source ~/.profile` or log out and back in).
- **Wallpaper does not change on GNOME dark mode:** Check `autowallpaper detect` and verify `gsettings get org.gnome.desktop.background picture-uri-dark`.
- **Service logs:** View recent logs in the **Settings & Service** tab or in `~/.local/state/autowallpaper/autowallpaper.log`.
- **Running tests:**
  ```bash
  python3 -m unittest discover -s tests -v
  ```

---

## Repository Structure

```text
autowallpaper-studio/
├── autowallpaper/              # Wallpaper rotation CLI & systemd daemon
│   ├── __init__.py
│   └── cli.py
├── autowallpaper_studio/       # PySide6 desktop GUI application
│   ├── __init__.py
│   ├── app.py
│   ├── backend.py
│   ├── main_window.py
│   ├── theme.py
│   └── widgets.py
├── assets/                     # Desktop entry, vector SVG icon, & screenshots
│   ├── screenshots/
│   │   ├── categories.webp
│   │   ├── dashboard.webp
│   │   ├── gallery.webp
│   │   └── settings.webp
│   ├── autowallpaper-studio.desktop
│   └── autowallpaper-studio.svg
├── config/
│   └── config.example.json
├── systemd/
│   └── autowallpaper.service
├── tests/                      # Isolated unit, GUI, and installer tests
│   ├── __init__.py
│   ├── test_cli_and_backend.py
│   ├── test_gui.py
│   └── test_installer.py
├── install.sh
├── uninstall.sh
├── pyproject.toml
├── requirements.txt
├── CONTRIBUTING.md
├── LICENSE
└── README.md
```

---

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines.

## License

Licensed under the [MIT License](LICENSE).

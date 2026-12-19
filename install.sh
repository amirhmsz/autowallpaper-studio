#!/usr/bin/env bash
set -euo pipefail

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    cat <<'EOF'
Usage: ./install.sh

Install or upgrade AutoWallpaper Studio in user space (no sudo required):
  - CLI & daemon:      ~/.local/bin/autowallpaper
  - Studio GUI:        ~/.local/bin/autowallpaper-studio
  - Desktop launcher:  ~/.local/share/applications/autowallpaper-studio.desktop
  - Vector icon:       ~/.local/share/icons/hicolor/scalable/apps/autowallpaper-studio.svg
  - Systemd service:   ~/.config/systemd/user/autowallpaper.service
  - Config (if new):   ~/.config/autowallpaper/config.json
  - Wallpaper dirs:    ~/Pictures/AutoWallpapers/<Category>/
EOF
    exit 0
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$DATA_HOME/autowallpaper-studio"
VENV_DIR="$APP_DIR/venv"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
DESKTOP_DIR="$DATA_HOME/applications"
SYSTEMD_USER_DIR="$CONFIG_HOME/systemd/user"
WALLPAPER_DIR="$HOME/Pictures/AutoWallpapers"

echo "==> Installing AutoWallpaper Studio into user space..."

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required. Install it with: sudo apt install -y python3 python3-venv python3-pip" >&2
    exit 1
fi

PYTHON_BIN="$(command -v python3)"

if [ -e "$APP_DIR" ] && [ ! -d "$APP_DIR" ]; then
    echo "Error: $APP_DIR exists and is not a directory." >&2
    exit 1
fi

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR" "$DESKTOP_DIR" "$SYSTEMD_USER_DIR" "$CONFIG_HOME/autowallpaper"
mkdir -p "$WALLPAPER_DIR"/{Anime,Nature,Ocean,Sunsets,Cars,Minimalist,Space,Misc}

if "$PYTHON_BIN" -c "import PySide6.QtWidgets, PIL" >/dev/null 2>&1; then
    echo "==> Using system Python (PySide6 and Pillow already available)..."
    rm -rf "$APP_DIR/autowallpaper" "$APP_DIR/autowallpaper_studio"
    cp -r "$REPO_DIR/autowallpaper" "$REPO_DIR/autowallpaper_studio" "$APP_DIR/"
    rm -f "$BIN_DIR/autowallpaper" "$BIN_DIR/autowallpaper-studio"
    cat > "$BIN_DIR/autowallpaper" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PYTHON_BIN" -m autowallpaper.cli "\$@"
EOF
    cat > "$BIN_DIR/autowallpaper-studio" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PYTHON_BIN" -m autowallpaper_studio.app "\$@"
EOF
    chmod +x "$BIN_DIR/autowallpaper" "$BIN_DIR/autowallpaper-studio"
else
    if [ ! -d "$VENV_DIR" ]; then
        echo "==> Creating Python virtual environment..."
        if ! "$PYTHON_BIN" -m venv --system-site-packages "$VENV_DIR"; then
            rm -rf "$VENV_DIR"
            echo "Error: Failed to create Python venv (missing python3-venv)." >&2
            echo "On Ubuntu, install prerequisites with one of:" >&2
            echo "  sudo apt install -y python3-venv python3-pip" >&2
            echo "  # or: sudo apt install -y python3-pyside6.qtwidgets python3-pyside6.qtsvg python3-pil" >&2
            exit 1
        fi
    fi
    echo "==> Installing package and dependencies in virtual environment..."
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    "$VENV_DIR/bin/python" -m pip install "$REPO_DIR"
    ln -sfn "$VENV_DIR/bin/autowallpaper" "$BIN_DIR/autowallpaper"
    ln -sfn "$VENV_DIR/bin/autowallpaper-studio" "$BIN_DIR/autowallpaper-studio"
fi

if [ ! -f "$CONFIG_HOME/autowallpaper/config.json" ]; then
    cp "$REPO_DIR/config/config.example.json" "$CONFIG_HOME/autowallpaper/config.json"
    echo "==> Created default config at $CONFIG_HOME/autowallpaper/config.json"
else
    echo "==> Preserved existing config at $CONFIG_HOME/autowallpaper/config.json"
fi

cp "$REPO_DIR/assets/autowallpaper-studio.svg" "$ICON_DIR/autowallpaper-studio.svg"
sed "s|^Exec=.*|Exec=$BIN_DIR/autowallpaper-studio|" \
    "$REPO_DIR/assets/autowallpaper-studio.desktop" > "$DESKTOP_DIR/autowallpaper-studio.desktop"

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DESKTOP_DIR" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" || true

cp "$REPO_DIR/systemd/autowallpaper.service" "$SYSTEMD_USER_DIR/autowallpaper.service"
if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user enable --now autowallpaper.service || true
fi

echo
echo "Installation complete!"
echo "- Add wallpapers into: $WALLPAPER_DIR/<Category>/"
echo "- Launch GUI:          autowallpaper-studio (or from your Applications menu)"
echo "- CLI usage:           autowallpaper status"

#!/usr/bin/env bash
set -euo pipefail

REMOVE_CONFIG="ask"
for arg in "$@"; do
    case "$arg" in
        -h|--help)
            cat <<'EOF'
Usage: ./uninstall.sh [--keep-config | --remove-config]

Uninstall AutoWallpaper Studio files installed in user space.
Personal wallpapers in ~/Pictures/AutoWallpapers are NEVER deleted.
By default, configuration in ~/.config/autowallpaper is preserved unless
explicitly confirmed interactively or --remove-config is passed.
EOF
            exit 0
            ;;
        --keep-config)
            REMOVE_CONFIG="no"
            ;;
        --remove-config)
            REMOVE_CONFIG="yes"
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$DATA_HOME/autowallpaper-studio"
CACHE_DIR="$CACHE_HOME/autowallpaper-studio"
CONFIG_DIR="$CONFIG_HOME/autowallpaper"
STATE_DIR="$STATE_HOME/autowallpaper"

echo "==> Uninstalling AutoWallpaper Studio (wallpapers in ~/Pictures/AutoWallpapers will be kept)..."

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now autowallpaper.service >/dev/null 2>&1 || true
fi

rm -f "$CONFIG_HOME/systemd/user/autowallpaper.service"
command -v systemctl >/dev/null 2>&1 && systemctl --user daemon-reload >/dev/null 2>&1 || true

rm -f "$BIN_DIR/autowallpaper" "$BIN_DIR/autowallpaper-studio"
rm -f "$DATA_HOME/applications/autowallpaper-studio.desktop"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/autowallpaper-studio.svg"

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true

# Remove only AutoWallpaper Studio's own subdirectories/files
rm -rf "$APP_DIR/venv" "$APP_DIR/autowallpaper" "$APP_DIR/autowallpaper_studio"
rmdir "$APP_DIR" 2>/dev/null || true

rm -rf "$CACHE_DIR/thumbs"
rmdir "$CACHE_DIR" 2>/dev/null || true

if [ -d "$CONFIG_DIR" ] || [ -d "$STATE_DIR" ]; then
    do_purge="no"
    if [ "$REMOVE_CONFIG" = "yes" ]; then
        do_purge="yes"
    elif [ "$REMOVE_CONFIG" = "ask" ] && [ -t 0 ]; then
        read -r -p "Also remove configuration and logs in $CONFIG_DIR and $STATE_DIR? [y/N] " reply
        case "$reply" in
            [yY]|[yY][eE][sS]) do_purge="yes" ;;
        esac
    fi

    if [ "$do_purge" = "yes" ]; then
        rm -f "$CONFIG_DIR/config.json" "$CONFIG_DIR/config.json.bak"
        rmdir "$CONFIG_DIR" 2>/dev/null || true
        rm -f "$STATE_DIR/state.json" "$STATE_DIR/daemon.pid" "$STATE_DIR/autowallpaper.lock" \
              "$STATE_DIR/autowallpaper.log" "$STATE_DIR/autowallpaper.log."*
        rmdir "$STATE_DIR" 2>/dev/null || true
        echo "Uninstall complete. Application, configuration, and logs removed; wallpapers in ~/Pictures/AutoWallpapers were preserved."
    else
        echo "Uninstall complete. Configuration ($CONFIG_DIR) and wallpapers (~/Pictures/AutoWallpapers) were preserved."
    fi
else
    echo "Uninstall complete. Wallpapers (~/Pictures/AutoWallpapers) were preserved."
fi

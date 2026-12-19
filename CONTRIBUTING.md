# Contributing to AutoWallpaper Studio

Contributions are welcome! Here is how to get started locally:

## Development Setup

```bash
git clone https://github.com/amirhmsz/autowallpaper-studio.git
cd autowallpaper-studio
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e .
```

Run the GUI directly from source:

```bash
python3 -m autowallpaper_studio.app
```

Run the CLI directly from source:

```bash
python3 -m autowallpaper.cli status
```

## Guidelines

- Keep all user paths portable (`Path.home()`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME`). Never hardcode personal usernames or home directories.
- Never block the Qt GUI thread with synchronous subprocesses or full-resolution image decoding; keep `QRunnable` lifecycles bound to `MainWindow`.
- Validate `.desktop` changes with `desktop-file-validate assets/autowallpaper-studio.desktop`.
- Do not commit personal wallpapers, logs, or runtime config files.

## Pull Requests

1. Fork the repository and create a descriptive feature or bugfix branch.
2. Test both `autowallpaper` CLI and `autowallpaper-studio` GUI on Ubuntu (Wayland or X11), and run the isolated test suite (`python3 -m unittest discover -s tests -v`).
3. Open a pull request describing what changed and why.

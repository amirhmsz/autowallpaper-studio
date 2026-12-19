"""Main window and views for AutoWallpaper Studio."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import time

from PIL import Image
from PySide6.QtCore import (
    QFileSystemWatcher, QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
)
from PySide6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget
)

from . import backend
from .widgets import (
    CategoryCard, PreviewDialog, RoundedImageWidget, ToastBanner,
    ToggleSwitch, WallpaperCard
)

INTERVAL_PRESETS = [
    ("5 min", 5),
    ("10 min", 10),
    ("15 min", 15),
    ("20 min", 20),
    ("30 min", 30),
    ("1 hour", 60),
]

HERO_CACHE_LIMIT = 4


class WorkerSignals(QObject):
    finished = Signal(object, bool, str, object)


class CommandWorker(QRunnable):
    """Run blocking CLI or systemctl commands off the UI thread."""

    def __init__(self, fn, *args):
        super().__init__()
        self.setAutoDelete(False)
        self.fn = fn
        self.args = args
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        ok = False
        msg = ""
        try:
            ok, msg = self.fn(*self.args)
        except Exception as exc:
            ok, msg = False, str(exc)
        try:
            self.signals.finished.emit(self, ok, msg, None)
        except RuntimeError:
            pass


class SnapshotWorker(QRunnable):
    """Build AppSnapshot off the UI thread."""

    def __init__(self, wallpaper_cache):
        super().__init__()
        self.setAutoDelete(False)
        self.wallpaper_cache = wallpaper_cache
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            snap, new_cache = backend.build_snapshot(self.wallpaper_cache)
            self.signals.finished.emit(self, True, "", (snap, new_cache))
        except Exception as exc:
            try:
                self.signals.finished.emit(self, False, str(exc), None)
            except RuntimeError:
                pass


class ThumbSignals(QObject):
    ready = Signal(object, str, QImage)


class ThumbnailWorker(QRunnable):
    """Load or generate small cached gallery thumbnail off the GUI thread."""

    def __init__(self, path: Path):
        super().__init__()
        self.setAutoDelete(False)
        self.path = path
        self.signals = ThumbSignals()

    @Slot()
    def run(self) -> None:
        img = QImage()
        try:
            thumb_path = backend.get_or_create_disk_thumb(self.path, max_w=360, max_h=202)
            if thumb_path and thumb_path.exists():
                reader = QImageReader(str(thumb_path))
                img = reader.read()
        except Exception:
            img = QImage()
        try:
            self.signals.ready.emit(self, str(self.path), img)
        except RuntimeError:
            pass


class HeroImageWorker(QRunnable):
    """Decode scaled dashboard hero image off the GUI thread."""

    def __init__(self, path: Path):
        super().__init__()
        self.setAutoDelete(False)
        self.path = path
        self.signals = ThumbSignals()

    @Slot()
    def run(self) -> None:
        img = QImage()
        try:
            with Image.open(self.path) as im:
                if im.format == "JPEG":
                    im.draft("RGB", (960, 540))
                if im.mode != "RGB":
                    im = im.convert("RGB")
                im.thumbnail((960, 540), Image.Resampling.LANCZOS)
                data = im.tobytes("raw", "RGB")
                qimg = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888)
                img = qimg.copy()
        except Exception:
            img = QImage()
        try:
            self.signals.ready.emit(self, str(self.path), img)
        except RuntimeError:
            pass


class MainWindow(QMainWindow):
    def __init__(self, icon_path: Path | None = None):
        super().__init__()
        self.setWindowTitle("AutoWallpaper Studio")
        self.resize(1120, 680)
        self.setMinimumSize(860, 560)
        if icon_path and icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # Dedicated thread pool with bounded concurrency to prevent CPU/RAM spikes
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self._active_workers: set[QRunnable] = set()
        self._cmd_meta: dict[QRunnable, tuple[bool, str]] = {}
        self._closing = False

        self.snapshot: backend.AppSnapshot | None = None
        self._wallpaper_scan_cache = None
        self.thumb_cache: dict[str, QPixmap] = {}
        self._hero_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._current_hero_path: str | None = None
        self._pending_hero_path: str | None = None

        self.gallery_cards: dict[str, WallpaperCard] = {}
        self.category_cards: dict[str, CategoryCard] = {}
        self.pending_thumbs: set[str] = set()
        self.selected_gallery_cat = "All"
        self.gallery_search_text = ""

        self._refresh_in_flight = False
        self._switch_in_flight = False
        self._cat_in_flight = False
        self._last_gallery_cols = 0
        self._last_rot_pill_state = ""
        self._last_svc_pill_state = ""
        self._last_paused_btn_state: bool | None = None
        self._last_log_text = ""

        self._build_ui()
        self._setup_watchers_and_timers()
        self.refresh_all()

    # ------------------------------------------------------------------ UI setup
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(16, 20, 16, 16)
        sb_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        badge = QLabel("AW")
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(36, 36)
        badge.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #6366f1, stop:1 #8b5cf6);"
            "color: white; font-weight: 800; font-size: 13px; border-radius: 10px;"
        )
        brand_row.addWidget(badge)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        t1 = QLabel("AutoWallpaper")
        t1.setObjectName("BrandTitle")
        t2 = QLabel("Studio")
        t2.setObjectName("BrandSubtitle")
        brand_text.addWidget(t1)
        brand_text.addWidget(t2)
        brand_row.addLayout(brand_text)
        sb_layout.addLayout(brand_row)
        sb_layout.addSpacing(18)

        self.nav_buttons: list[QPushButton] = []
        nav_items = [
            ("◆  Dashboard", 0),
            ("⊞  Gallery", 1),
            ("◈  Categories", 2),
            ("⚙  Settings & Service", 3),
        ]
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self.switch_page(i))
            sb_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        sb_layout.addStretch()

        sb_status = QFrame()
        sb_status.setObjectName("SubCard")
        sb_st_layout = QVBoxLayout(sb_status)
        sb_st_layout.setContentsMargins(12, 10, 12, 10)
        sb_st_layout.setSpacing(4)
        self.sb_service_lbl = QLabel("Service: checking…")
        self.sb_service_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #e6edf3;")
        self.sb_pool_lbl = QLabel("Wallpapers: —")
        self.sb_pool_lbl.setObjectName("MutedLabel")
        sb_st_layout.addWidget(self.sb_service_lbl)
        sb_st_layout.addWidget(self.sb_pool_lbl)
        sb_layout.addWidget(sb_status)

        main_layout.addWidget(sidebar)

        # Content stack
        self.stack = QStackedWidget()
        main_layout.addWidget(self.stack, 1)

        self.stack.addWidget(self._build_dashboard_page())
        self.stack.addWidget(self._build_gallery_page())
        self.stack.addWidget(self._build_categories_page())
        self.stack.addWidget(self._build_settings_page())

        self.toast = ToastBanner(self)
        self.switch_page(0)

    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(widget)
        return scroll

    # ------------------------------------------------------------- Dashboard
    def _build_dashboard_page(self) -> QScrollArea:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(28, 24, 28, 28)
        root.setSpacing(18)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        sub = QLabel("Live overview of your desktop wallpaper and automatic rotation")
        sub.setObjectName("PageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box, 1)

        refresh_btn = QPushButton("↻  Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(self.refresh_all)
        header.addWidget(refresh_btn)
        root.addLayout(header)

        hero = QFrame()
        hero.setObjectName("Card")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(18, 18, 18, 18)
        hero_layout.setSpacing(14)

        self.hero_preview = RoundedImageWidget(radius=12, cover=True)
        self.hero_preview.setMinimumHeight(270)
        self.hero_preview.setMaximumHeight(340)
        self.hero_preview.set_placeholder("No active wallpaper detected")
        hero_layout.addWidget(self.hero_preview)

        info_row = QHBoxLayout()
        info_row.setSpacing(14)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(6)
        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        self.hero_cat_pill = QLabel("Unknown")
        self.hero_cat_pill.setObjectName("PillBadge")
        self.hero_res_lbl = QLabel("—")
        self.hero_res_lbl.setObjectName("MutedLabel")
        pills_row.addWidget(self.hero_cat_pill)
        pills_row.addWidget(self.hero_res_lbl)
        pills_row.addStretch()
        meta_col.addLayout(pills_row)

        self.hero_name_lbl = QLabel("No wallpaper active")
        self.hero_name_lbl.setStyleSheet("font-size: 16px; font-weight: 600; color: #f8fafc;")
        self.hero_name_lbl.setWordWrap(True)
        meta_col.addWidget(self.hero_name_lbl)
        info_row.addLayout(meta_col, 1)

        btn_col = QHBoxLayout()
        btn_col.setSpacing(10)
        self.open_loc_btn = QPushButton("Open Location")
        self.open_loc_btn.setObjectName("SecondaryButton")
        self.open_loc_btn.clicked.connect(self._open_current_location)
        btn_col.addWidget(self.open_loc_btn)

        self.next_btn = QPushButton("Next Wallpaper  →")
        self.next_btn.setObjectName("PrimaryButton")
        self.next_btn.clicked.connect(self._trigger_next)
        btn_col.addWidget(self.next_btn)
        info_row.addLayout(btn_col)

        hero_layout.addLayout(info_row)
        root.addWidget(hero)

        cols = QHBoxLayout()
        cols.setSpacing(16)

        rot_card = QFrame()
        rot_card.setObjectName("Card")
        rot_lay = QVBoxLayout(rot_card)
        rot_lay.setContentsMargins(18, 16, 18, 16)
        rot_lay.setSpacing(10)

        rot_top = QHBoxLayout()
        rot_title = QLabel("Automatic Rotation")
        rot_title.setObjectName("SectionHeader")
        self.rot_status_pill = QLabel("Checking")
        self.rot_status_pill.setObjectName("StatusPill")
        rot_top.addWidget(rot_title)
        rot_top.addStretch()
        rot_top.addWidget(self.rot_status_pill)
        rot_lay.addLayout(rot_top)

        self.countdown_lbl = QLabel("—")
        self.countdown_lbl.setObjectName("BigValue")
        rot_lay.addWidget(self.countdown_lbl)

        self.interval_info_lbl = QLabel("Interval: 10 minutes")
        self.interval_info_lbl.setObjectName("MutedLabel")
        rot_lay.addWidget(self.interval_info_lbl)

        rot_btns = QHBoxLayout()
        rot_btns.setSpacing(10)
        self.pause_resume_btn = QPushButton("Pause Rotation")
        self.pause_resume_btn.setObjectName("SecondaryButton")
        self.pause_resume_btn.clicked.connect(self._toggle_pause)
        rot_btns.addWidget(self.pause_resume_btn)

        go_settings_btn = QPushButton("Interval Settings")
        go_settings_btn.setObjectName("SecondaryButton")
        go_settings_btn.clicked.connect(lambda: self.switch_page(3))
        rot_btns.addWidget(go_settings_btn)
        rot_lay.addLayout(rot_btns)
        cols.addWidget(rot_card, 1)

        pool_card = QFrame()
        pool_card.setObjectName("Card")
        pool_lay = QVBoxLayout(pool_card)
        pool_lay.setContentsMargins(18, 16, 18, 16)
        pool_lay.setSpacing(10)

        pool_top = QHBoxLayout()
        pool_title = QLabel("Wallpaper Library")
        pool_title.setObjectName("SectionHeader")
        pool_top.addWidget(pool_title)
        pool_top.addStretch()
        go_gal_btn = QPushButton("Browse All")
        go_gal_btn.setObjectName("SecondaryButton")
        go_gal_btn.setStyleSheet("padding: 5px 12px; font-size: 12px;")
        go_gal_btn.clicked.connect(lambda: self.switch_page(1))
        pool_top.addWidget(go_gal_btn)
        pool_lay.addLayout(pool_top)

        self.pool_total_lbl = QLabel("0 wallpapers")
        self.pool_total_lbl.setObjectName("BigValue")
        pool_lay.addWidget(self.pool_total_lbl)

        self.pool_cats_lbl = QLabel("Active categories: —")
        self.pool_cats_lbl.setObjectName("MutedLabel")
        self.pool_cats_lbl.setWordWrap(True)
        pool_lay.addWidget(self.pool_cats_lbl)
        pool_lay.addStretch()

        cols.addWidget(pool_card, 1)
        root.addLayout(cols)
        root.addStretch()
        return self._wrap_scroll(page)

    # --------------------------------------------------------------- Gallery
    def _build_gallery_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(28, 24, 28, 16)
        root.setSpacing(14)

        top = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("Wallpaper Gallery")
        title.setObjectName("PageTitle")
        self.gallery_sub_lbl = QLabel("Local collection — click any wallpaper to preview or apply")
        self.gallery_sub_lbl.setObjectName("PageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.gallery_sub_lbl)
        top.addLayout(title_box, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search filename…")
        self.search_input.setFixedWidth(220)
        self.search_input.textChanged.connect(self._on_search_changed)
        top.addWidget(self.search_input)
        root.addLayout(top)

        self.filter_row = QHBoxLayout()
        self.filter_row.setSpacing(8)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        root.addLayout(self.filter_row)

        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.gallery_container = QWidget()
        self.gallery_grid = QGridLayout(self.gallery_container)
        self.gallery_grid.setContentsMargins(0, 4, 4, 16)
        self.gallery_grid.setSpacing(14)
        self.gallery_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.gallery_scroll.setWidget(self.gallery_container)
        root.addWidget(self.gallery_scroll, 1)
        return page

    # ------------------------------------------------------------ Categories
    def _build_categories_page(self) -> QScrollArea:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(28, 24, 28, 28)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = QLabel("Category Management")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Enable or disable wallpaper categories. Only folders with usable images are shown as available."
        )
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box, 1)

        open_dir_btn = QPushButton("Open Wallpapers Folder")
        open_dir_btn.setObjectName("SecondaryButton")
        open_dir_btn.clicked.connect(self._open_wallpapers_folder)
        header.addWidget(open_dir_btn)
        root.addLayout(header)

        self.cat_grid_widget = QWidget()
        self.cat_grid = QGridLayout(self.cat_grid_widget)
        self.cat_grid.setContentsMargins(0, 0, 0, 0)
        self.cat_grid.setSpacing(12)
        root.addWidget(self.cat_grid_widget)

        self.empty_cats_note = QLabel()
        self.empty_cats_note.setObjectName("MutedLabel")
        self.empty_cats_note.setWordWrap(True)
        root.addWidget(self.empty_cats_note)

        root.addStretch()
        return self._wrap_scroll(page)

    # -------------------------------------------------------------- Settings
    def _build_settings_page(self) -> QScrollArea:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(28, 24, 28, 28)
        root.setSpacing(18)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = QLabel("Rotation & Service Settings")
        title.setObjectName("PageTitle")
        sub = QLabel("Configure rotation timing and manage autowallpaper.service")
        sub.setObjectName("PageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        root.addLayout(title_box)

        int_card = QFrame()
        int_card.setObjectName("Card")
        int_lay = QVBoxLayout(int_card)
        int_lay.setContentsMargins(20, 18, 20, 18)
        int_lay.setSpacing(14)

        int_hdr = QLabel("Rotation Interval")
        int_hdr.setObjectName("SectionHeader")
        int_lay.addWidget(int_hdr)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(10)
        self.preset_group = QButtonGroup(self)
        self.preset_group.setExclusive(True)
        self.preset_buttons: dict[int, QPushButton] = {}
        for label, mins in INTERVAL_PRESETS:
            b = QPushButton(label)
            b.setObjectName("PresetButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, m=mins: self._apply_interval(m))
            preset_row.addWidget(b)
            self.preset_group.addButton(b)
            self.preset_buttons[mins] = b
        int_lay.addLayout(preset_row)

        custom_row = QHBoxLayout()
        custom_row.setSpacing(10)
        custom_lbl = QLabel("Custom interval (minutes):")
        custom_lbl.setObjectName("MutedLabel")
        self.custom_spin = QSpinBox()
        self.custom_spin.setRange(1, 1440)
        self.custom_spin.setValue(10)
        self.custom_spin.setSuffix(" min")
        self.custom_spin.setFixedWidth(120)
        apply_custom_btn = QPushButton("Apply Custom")
        apply_custom_btn.setObjectName("SecondaryButton")
        apply_custom_btn.clicked.connect(lambda: self._apply_interval(self.custom_spin.value()))
        custom_row.addWidget(custom_lbl)
        custom_row.addWidget(self.custom_spin)
        custom_row.addWidget(apply_custom_btn)
        custom_row.addStretch()
        int_lay.addLayout(custom_row)
        root.addWidget(int_card)

        svc_card = QFrame()
        svc_card.setObjectName("Card")
        svc_lay = QVBoxLayout(svc_card)
        svc_lay.setContentsMargins(20, 18, 20, 18)
        svc_lay.setSpacing(14)

        svc_top = QHBoxLayout()
        svc_hdr = QLabel("Background Service (autowallpaper.service)")
        svc_hdr.setObjectName("SectionHeader")
        self.svc_status_pill = QLabel("Checking")
        self.svc_status_pill.setObjectName("StatusPill")
        svc_top.addWidget(svc_hdr)
        svc_top.addStretch()
        svc_top.addWidget(self.svc_status_pill)
        svc_lay.addLayout(svc_top)

        svc_btns = QHBoxLayout()
        svc_btns.setSpacing(10)
        self.svc_start_btn = QPushButton("Start Service")
        self.svc_start_btn.setObjectName("PrimaryButton")
        self.svc_start_btn.clicked.connect(lambda: self._service_action("start"))

        self.svc_stop_btn = QPushButton("Stop Service")
        self.svc_stop_btn.setObjectName("DangerButton")
        self.svc_stop_btn.clicked.connect(lambda: self._service_action("stop"))

        self.svc_restart_btn = QPushButton("Restart Service")
        self.svc_restart_btn.setObjectName("SecondaryButton")
        self.svc_restart_btn.clicked.connect(lambda: self._service_action("restart"))

        svc_btns.addWidget(self.svc_start_btn)
        svc_btns.addWidget(self.svc_stop_btn)
        svc_btns.addWidget(self.svc_restart_btn)
        svc_btns.addStretch()
        svc_lay.addLayout(svc_btns)

        autostart_row = QHBoxLayout()
        autostart_text = QVBoxLayout()
        autostart_text.setSpacing(2)
        as_title = QLabel("Start automatically at login")
        as_title.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.autostart_sub = QLabel("Autostart status: checking…")
        self.autostart_sub.setObjectName("MutedLabel")
        autostart_text.addWidget(as_title)
        autostart_text.addWidget(self.autostart_sub)
        autostart_row.addLayout(autostart_text, 1)

        self.autostart_switch = ToggleSwitch(checked=True)
        self.autostart_switch.toggled.connect(self._toggle_autostart)
        autostart_row.addWidget(self.autostart_switch)
        svc_lay.addLayout(autostart_row)
        root.addWidget(svc_card)

        log_card = QFrame()
        log_card.setObjectName("Card")
        log_lay = QVBoxLayout(log_card)
        log_lay.setContentsMargins(20, 16, 20, 18)
        log_lay.setSpacing(10)

        log_top = QHBoxLayout()
        log_hdr = QLabel("Recent Service Logs")
        log_hdr.setObjectName("SectionHeader")
        log_ref_btn = QPushButton("↻  Reload Logs")
        log_ref_btn.setObjectName("SecondaryButton")
        log_ref_btn.setStyleSheet("padding: 5px 12px; font-size: 12px;")
        log_ref_btn.clicked.connect(self._refresh_logs)
        log_top.addWidget(log_hdr)
        log_top.addStretch()
        log_top.addWidget(log_ref_btn)
        log_lay.addLayout(log_top)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(160)
        self.log_view.setStyleSheet("font-family: monospace; font-size: 11px;")
        log_lay.addWidget(self.log_view)
        root.addWidget(log_card)

        root.addStretch()
        return self._wrap_scroll(page)

    # ------------------------------------------------- Watchers & Periodic Sync
    def _setup_watchers_and_timers(self) -> None:
        self.watcher = QFileSystemWatcher(self)
        self._register_watch_paths()
        self.watcher.directoryChanged.connect(self._schedule_refresh)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self.refresh_all)

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._update_countdown)
        self._countdown_timer.start()

        self._svc_poll_timer = QTimer(self)
        self._svc_poll_timer.setInterval(5000)
        self._svc_poll_timer.timeout.connect(self.refresh_all)
        self._svc_poll_timer.start()

    def _register_watch_paths(self) -> None:
        if self._closing:
            return
        existing = set(self.watcher.directories())
        targets: list[Path] = [backend.CONFIG_PATH.parent, backend.STATE_PATH.parent]
        wdir = Path(backend.load_config().get("wallpaper_dir", "")).expanduser()
        if wdir.is_dir():
            targets.append(wdir)
            for sub in wdir.iterdir():
                if sub.is_dir() and not sub.name.startswith("."):
                    targets.append(sub)
        for p in targets:
            if p.exists() and str(p) not in existing:
                self.watcher.addPath(str(p))

    def _schedule_refresh(self, _path: str = "") -> None:
        if self._closing:
            return
        self._register_watch_paths()
        self._debounce.start()

    # ----------------------------------------------------------- Refresh Logic
    def refresh_all(self) -> None:
        if self._closing or self._refresh_in_flight:
            return
        self._refresh_in_flight = True
        worker = SnapshotWorker(self._wallpaper_scan_cache)
        self._active_workers.add(worker)
        worker.signals.finished.connect(self._on_snapshot_ready, Qt.QueuedConnection)
        self.pool.start(worker)

    @Slot(object, bool, str, object)
    def _on_snapshot_ready(self, worker: QRunnable, ok: bool, msg: str, payload: object) -> None:
        self._active_workers.discard(worker)
        self._refresh_in_flight = False
        if self._closing:
            return
        if not ok or payload is None:
            self.show_toast(f"Failed to read wallpaper state: {msg}", "error")
            return

        snap, new_cache = payload
        self._wallpaper_scan_cache = new_cache
        old_paths = [w.path for w in self.snapshot.wallpapers] if self.snapshot else None
        new_paths = [w.path for w in snap.wallpapers]
        self.snapshot = snap

        self._register_watch_paths()
        self._update_sidebar(snap)
        self._update_dashboard(snap)
        self._update_settings(snap)

        if old_paths != new_paths:
            self._rebuild_gallery_filters(snap)
            self._rebuild_gallery_grid(snap)
            self._rebuild_categories(snap)
        else:
            self._update_gallery_current_highlight(snap.last_wallpaper)
            self._update_categories_state(snap)

        self._update_countdown()
        if self.stack.currentIndex() == 3:
            self._refresh_logs()

    def _update_sidebar(self, snap: backend.AppSnapshot) -> None:
        if snap.service_active == "active":
            state_txt = "Paused" if snap.paused else "Running"
        else:
            state_txt = "Stopped"
        self.sb_service_lbl.setText(f"Service: {state_txt}")
        self.sb_pool_lbl.setText(f"{len(snap.wallpapers)} usable wallpapers")

    def _update_dashboard(self, snap: backend.AppSnapshot) -> None:
        current_item = None
        if snap.last_wallpaper:
            for w in snap.wallpapers:
                if w.path == snap.last_wallpaper:
                    current_item = w
                    break
            if current_item is None and snap.last_wallpaper.exists():
                current_item = backend.probe_image(
                    snap.last_wallpaper, snap.last_wallpaper.parent.name
                )

        if current_item:
            self.hero_cat_pill.setText(current_item.category)
            self.hero_res_lbl.setText(f"{current_item.resolution_text}  •  {current_item.size_text}")
            self.hero_name_lbl.setText(current_item.filename)
            self.open_loc_btn.setEnabled(True)
            self._load_hero_image(current_item.path)
        else:
            self.hero_cat_pill.setText("None")
            self.hero_res_lbl.setText("—")
            self.hero_name_lbl.setText("No wallpaper active yet")
            self.open_loc_btn.setEnabled(False)
            self._current_hero_path = None
            self.hero_preview.set_pixmap(None)

        if snap.service_active != "active":
            self._set_status_pill(self.rot_status_pill, "Service Stopped", "stopped", "_last_rot_pill_state")
        elif snap.paused:
            self._set_status_pill(self.rot_status_pill, "Paused", "paused", "_last_rot_pill_state")
        else:
            self._set_status_pill(self.rot_status_pill, "Active", "running", "_last_rot_pill_state")

        mins = int(snap.interval_minutes) if snap.interval_minutes.is_integer() else snap.interval_minutes
        unit = "minute" if mins == 1 else "minutes"
        self.interval_info_lbl.setText(f"Configured interval: {mins} {unit}")

        if self._last_paused_btn_state != snap.paused:
            self._last_paused_btn_state = snap.paused
            if snap.paused:
                self.pause_resume_btn.setText("▶  Resume Rotation")
                self.pause_resume_btn.setObjectName("PrimaryButton")
            else:
                self.pause_resume_btn.setText("⏸  Pause Rotation")
                self.pause_resume_btn.setObjectName("SecondaryButton")
            self.pause_resume_btn.style().unpolish(self.pause_resume_btn)
            self.pause_resume_btn.style().polish(self.pause_resume_btn)

        self.pool_total_lbl.setText(f"{len(snap.wallpapers)} wallpapers")
        active_with_imgs = [
            f"{c} ({snap.category_counts.get(c, 0)})"
            for c in snap.enabled_categories
            if snap.category_counts.get(c, 0) > 0
        ]
        if active_with_imgs:
            self.pool_cats_lbl.setText("Active categories: " + ", ".join(active_with_imgs))
        else:
            self.pool_cats_lbl.setText("No active non-empty categories")

    def _load_hero_image(self, path: Path) -> None:
        key = str(path)
        if key == self._current_hero_path:
            return
        if key in self._hero_cache:
            self._hero_cache.move_to_end(key)
            self._current_hero_path = key
            self.hero_preview.set_pixmap(self._hero_cache[key], animate=True)
            return
        if key == self._pending_hero_path:
            return
        self._pending_hero_path = key
        worker = HeroImageWorker(path)
        self._active_workers.add(worker)
        worker.signals.ready.connect(self._on_hero_thumb_ready, Qt.QueuedConnection)
        self.pool.start(worker)

    @Slot(object, str, QImage)
    def _on_hero_thumb_ready(self, worker: QRunnable, path_str: str, img: QImage) -> None:
        self._active_workers.discard(worker)
        if self._pending_hero_path == path_str:
            self._pending_hero_path = None
        if self._closing or img.isNull():
            return
        pm = QPixmap.fromImage(img)
        self._hero_cache[path_str] = pm
        self._hero_cache.move_to_end(path_str)
        while len(self._hero_cache) > HERO_CACHE_LIMIT:
            self._hero_cache.popitem(last=False)
        if self.snapshot and self.snapshot.last_wallpaper and str(self.snapshot.last_wallpaper) == path_str:
            self._current_hero_path = path_str
            self.hero_preview.set_pixmap(pm, animate=True)

    def _update_countdown(self) -> None:
        snap = self.snapshot
        if not snap or self._closing:
            return
        if snap.service_active != "active":
            self.countdown_lbl.setText("Service Stopped")
            return
        if snap.paused:
            self.countdown_lbl.setText("Paused")
            return
        if snap.last_changed_at <= 0:
            self.countdown_lbl.setText("Pending")
            return

        remaining = int(snap.last_changed_at + snap.interval_minutes * 60.0 - time.time())
        if remaining <= 0:
            self.countdown_lbl.setText("Changing soon…")
        else:
            hrs, rem = divmod(remaining, 3600)
            mins, secs = divmod(rem, 60)
            if hrs > 0:
                self.countdown_lbl.setText(f"{hrs:d}:{mins:02d}:{secs:02d}")
            else:
                self.countdown_lbl.setText(f"{mins:02d}:{secs:02d}")

    def _update_settings(self, snap: backend.AppSnapshot) -> None:
        mins = snap.interval_minutes
        matched = False
        for preset_min, btn in self.preset_buttons.items():
            is_match = abs(mins - preset_min) < 1e-6
            btn.setChecked(is_match)
            if is_match:
                matched = True
        if not matched:
            self.preset_group.setExclusive(False)
            for btn in self.preset_buttons.values():
                btn.setChecked(False)
            self.preset_group.setExclusive(True)
        if not self.custom_spin.hasFocus():
            self.custom_spin.setValue(max(1, int(round(mins))))

        if snap.service_active == "active":
            self._set_status_pill(self.svc_status_pill, "Active (Running)", "running", "_last_svc_pill_state")
            self.svc_start_btn.setEnabled(False)
            self.svc_stop_btn.setEnabled(True)
        else:
            self._set_status_pill(self.svc_status_pill, f"Stopped ({snap.service_active})", "stopped", "_last_svc_pill_state")
            self.svc_start_btn.setEnabled(True)
            self.svc_stop_btn.setEnabled(False)

        is_enabled = snap.service_enabled == "enabled"
        self.autostart_switch.setCheckedNoAnim(is_enabled)
        self.autostart_sub.setText(f"Systemd autostart status: {snap.service_enabled}")

    def _set_status_pill(self, label: QLabel, text: str, state: str, cache_attr: str) -> None:
        label.setText(text)
        prev = getattr(self, cache_attr)
        if prev != state:
            setattr(self, cache_attr, state)
            label.setProperty("state", state)
            label.style().unpolish(label)
            label.style().polish(label)

    # -------------------------------------------------------- Gallery Building
    def _rebuild_gallery_filters(self, snap: backend.AppSnapshot) -> None:
        while self.filter_row.count():
            item = self.filter_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        available_cats = [c for c, cnt in snap.category_counts.items() if cnt > 0]
        if self.selected_gallery_cat != "All" and self.selected_gallery_cat not in available_cats:
            self.selected_gallery_cat = "All"

        chips = [("All", len(snap.wallpapers))] + [
            (c, snap.category_counts[c]) for c in available_cats
        ]
        for cat, cnt in chips:
            btn = QPushButton(f"{cat} ({cnt})")
            btn.setObjectName("ChipButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setChecked(cat == self.selected_gallery_cat)
            btn.clicked.connect(lambda _=False, c=cat: self._on_gallery_filter(c))
            self.filter_group.addButton(btn)
            self.filter_row.addWidget(btn)
        self.filter_row.addStretch()

    def _on_gallery_filter(self, category: str) -> None:
        self.selected_gallery_cat = category
        if self.snapshot:
            self._rebuild_gallery_grid(self.snapshot)

    def _on_search_changed(self, text: str) -> None:
        self.gallery_search_text = text.strip().lower()
        if self.snapshot:
            self._rebuild_gallery_grid(self.snapshot)

    def _gallery_columns(self) -> int:
        avail = max(300, self.gallery_scroll.viewport().width() - 16)
        return max(1, avail // 270)

    def _rebuild_gallery_grid(self, snap: backend.AppSnapshot) -> None:
        while self.gallery_grid.count():
            item = self.gallery_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.gallery_cards.clear()

        filtered = [
            w for w in snap.wallpapers
            if (self.selected_gallery_cat == "All" or w.category == self.selected_gallery_cat)
            and (not self.gallery_search_text or self.gallery_search_text in w.filename.lower())
        ]

        cols = self._gallery_columns()
        self._last_gallery_cols = cols

        if not filtered:
            empty = QLabel("No matching wallpapers found.")
            empty.setObjectName("MutedLabel")
            empty.setStyleSheet("padding: 32px; font-size: 14px;")
            self.gallery_grid.addWidget(empty, 0, 0)
            return

        for idx, item in enumerate(filtered):
            is_curr = snap.last_wallpaper is not None and item.path == snap.last_wallpaper
            card = WallpaperCard(item, is_current=is_curr)
            card.set_busy(self._switch_in_flight)
            card.clicked.connect(self._open_preview_dialog)
            card.set_requested.connect(self._set_specific_wallpaper)
            self.gallery_grid.addWidget(card, idx // cols, idx % cols)

            key = str(item.path)
            self.gallery_cards[key] = card
            if key in self.thumb_cache:
                card.set_thumbnail(self.thumb_cache[key])
            else:
                self._enqueue_thumb(item.path)

    def _enqueue_thumb(self, path: Path) -> None:
        key = str(path)
        if key in self.thumb_cache or key in self.pending_thumbs:
            return
        self.pending_thumbs.add(key)
        worker = ThumbnailWorker(path)
        self._active_workers.add(worker)
        worker.signals.ready.connect(self._on_gallery_thumb_ready, Qt.QueuedConnection)
        self.pool.start(worker)

    @Slot(object, str, QImage)
    def _on_gallery_thumb_ready(self, worker: QRunnable, path_str: str, img: QImage) -> None:
        self._active_workers.discard(worker)
        self.pending_thumbs.discard(path_str)
        if self._closing or img.isNull():
            return
        pm = QPixmap.fromImage(img)
        self.thumb_cache[path_str] = pm
        card = self.gallery_cards.get(path_str)
        if card is not None:
            card.set_thumbnail(pm)
        # Also populate any CategoryCard waiting for this preview
        if self.snapshot:
            for w in self.snapshot.wallpapers:
                if str(w.path) == path_str:
                    cat_card = self.category_cards.get(w.category)
                    if cat_card is not None:
                        cat_card.set_preview(pm)
                    break

    def _update_gallery_current_highlight(self, last_wp: Path | None) -> None:
        last_str = str(last_wp) if last_wp else None
        for p_str, card in self.gallery_cards.items():
            card.set_is_current(p_str == last_str)

    # ----------------------------------------------------- Categories Building
    def _rebuild_categories(self, snap: backend.AppSnapshot) -> None:
        while self.cat_grid.count():
            item = self.cat_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.category_cards.clear()

        available = [c for c, cnt in snap.category_counts.items() if cnt > 0]
        empty_cats = [c for c, cnt in snap.category_counts.items() if cnt == 0]

        first_by_cat: dict[str, Path] = {}
        for w in snap.wallpapers:
            if w.category not in first_by_cat:
                first_by_cat[w.category] = w.path

        for idx, cat in enumerate(available):
            cnt = snap.category_counts[cat]
            enabled = cat in snap.enabled_categories
            preview_pm = None
            sample = first_by_cat.get(cat)
            if sample:
                preview_pm = self.thumb_cache.get(str(sample))
                if preview_pm is None:
                    self._enqueue_thumb(sample)
            card = CategoryCard(cat, cnt, enabled, preview_pm)
            card.toggled_category.connect(self._on_category_toggled)
            self.cat_grid.addWidget(card, idx // 2, idx % 2)
            self.category_cards[cat] = card

        if empty_cats:
            self.empty_cats_note.setText(
                "Empty folders (hidden from available categories until images are added): "
                + ", ".join(empty_cats)
            )
            self.empty_cats_note.show()
        else:
            self.empty_cats_note.hide()

    def _update_categories_state(self, snap: backend.AppSnapshot) -> None:
        for cat, card in self.category_cards.items():
            card.set_count(snap.category_counts.get(cat, 0))
            card.set_enabled_state(cat in snap.enabled_categories)

    # ----------------------------------------------------------------- Actions
    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            active = "true" if i == index else "false"
            if btn.property("active") != active:
                btn.setProperty("active", active)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        if index == 3:
            self._refresh_logs()

    def _set_switching_state(self, busy: bool) -> None:
        self._switch_in_flight = busy
        self.next_btn.setEnabled(not busy)
        self.next_btn.setText("Switching…" if busy else "Next Wallpaper  →")
        for card in self.gallery_cards.values():
            card.set_busy(busy)

    def _set_categories_busy(self, busy: bool) -> None:
        self._cat_in_flight = busy
        for card in self.category_cards.values():
            card.switch.setEnabled(not busy)

    def _run_async_cmd(
        self,
        fn,
        args: list,
        success_msg: str,
        is_switch: bool = False,
        is_cat: bool = False,
    ) -> None:
        if self._closing:
            return
        if is_switch:
            if self._switch_in_flight:
                return
            self._set_switching_state(True)
        if is_cat:
            if self._cat_in_flight:
                return
            self._set_categories_busy(True)

        worker = CommandWorker(fn, *args)
        self._active_workers.add(worker)
        self._cmd_meta[worker] = (is_switch, is_cat, success_msg)
        worker.signals.finished.connect(self._on_command_finished, Qt.QueuedConnection)
        self.pool.start(worker)

    @Slot(object, bool, str, object)
    def _on_command_finished(self, worker: QRunnable, ok: bool, msg: str, _data: object) -> None:
        self._active_workers.discard(worker)
        is_switch, is_cat, success_msg = self._cmd_meta.pop(worker, (False, False, ""))
        if self._closing:
            return
        if is_switch:
            self._set_switching_state(False)
        if is_cat:
            self._set_categories_busy(False)
        if ok:
            self.show_toast(success_msg, "success")
        else:
            self.show_toast(msg or "Operation failed", "error", duration_ms=5000)
        self.refresh_all()

    def _trigger_next(self) -> None:
        self._run_async_cmd(
            backend.run_cli, [["next"]], "Switched to a new random wallpaper", is_switch=True
        )

    def _set_specific_wallpaper(self, item: backend.WallpaperItem) -> None:
        self._run_async_cmd(
            backend.run_cli, [["set", str(item.path)]], f"Applied {item.filename}", is_switch=True
        )

    def _open_preview_dialog(self, item: backend.WallpaperItem) -> None:
        dlg = PreviewDialog(item, self)
        dlg.set_wallpaper.connect(self._set_specific_wallpaper)
        dlg.open_location.connect(self._open_path)
        dlg.exec()

    def _open_current_location(self) -> None:
        if self.snapshot and self.snapshot.last_wallpaper:
            self._open_path(self.snapshot.last_wallpaper)

    def _open_wallpapers_folder(self) -> None:
        if self.snapshot:
            self._open_path(self.snapshot.wallpaper_dir)

    def _open_path(self, path: Path) -> None:
        ok, msg = backend.open_in_file_manager(path)
        if not ok:
            self.show_toast(msg, "error")

    def _toggle_pause(self) -> None:
        if not self.snapshot:
            return
        if self.snapshot.paused:
            self._run_async_cmd(backend.run_cli, [["resume"]], "Automatic rotation resumed")
        else:
            self._run_async_cmd(backend.run_cli, [["pause"]], "Automatic rotation paused")

    def _on_category_toggled(self, category: str, enabled: bool) -> None:
        if not self.snapshot:
            return
        current_enabled = list(self.snapshot.enabled_categories)
        available_non_empty = {
            c for c, cnt in self.snapshot.category_counts.items() if cnt > 0
        }
        if not enabled:
            remaining_active = [c for c in current_enabled if c != category and c in available_non_empty]
            if not remaining_active:
                self.show_toast(
                    "At least one category with wallpapers must remain enabled.", "error"
                )
                self._update_categories_state(self.snapshot)
                return
            self._run_async_cmd(
                backend.run_cli,
                [["categories", "--disable", category]],
                f"Disabled category: {category}",
                is_cat=True,
            )
        else:
            self._run_async_cmd(
                backend.run_cli,
                [["categories", "--enable", category]],
                f"Enabled category: {category}",
                is_cat=True,
            )

    def _apply_interval(self, minutes: int | float) -> None:
        self._run_async_cmd(
            backend.run_cli,
            [["interval", str(minutes)]],
            f"Rotation interval set to {minutes} minutes",
        )

    def _service_action(self, action: str) -> None:
        self._run_async_cmd(
            backend.run_systemctl, [[action]], f"Service {action} succeeded"
        )

    def _toggle_autostart(self, enable: bool) -> None:
        action = "enable" if enable else "disable"
        msg = "Autostart at login enabled" if enable else "Autostart at login disabled"
        self._run_async_cmd(backend.run_systemctl, [[action]], msg)

    def _refresh_logs(self) -> None:
        txt = backend.read_recent_logs(80)
        if txt != self._last_log_text:
            self._last_log_text = txt
            self.log_view.setPlainText(txt)
            sb = self.log_view.verticalScrollBar()
            sb.setValue(sb.maximum())

    # --------------------------------------------------------- Toast & Resize
    def show_toast(self, message: str, kind: str = "info", duration_ms: int = 3500) -> None:
        if self._closing:
            return
        self.toast.show_message(message, kind=kind, duration_ms=duration_ms)
        self._position_toast()

    def _position_toast(self) -> None:
        if not self.toast.isVisible():
            return
        w = min(420, max(240, self.width() // 3))
        self.toast.setFixedWidth(w)
        self.toast.adjustSize()
        x = self.width() - self.toast.width() - 22
        y = self.height() - self.toast.height() - 22
        self.toast.move(max(12, x), max(12, y))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_toast()
        if self.snapshot and self.stack.currentIndex() == 1:
            cols = self._gallery_columns()
            if cols != self._last_gallery_cols:
                self._rebuild_gallery_grid(self.snapshot)

    def closeEvent(self, event) -> None:
        self._closing = True
        self._countdown_timer.stop()
        self._svc_poll_timer.stop()
        self._debounce.stop()
        try:
            self.watcher.directoryChanged.disconnect(self._schedule_refresh)
        except Exception:
            pass
        self.pool.clear()
        self.pool.waitForDone(3000)
        self._active_workers.clear()
        self._hero_cache.clear()
        self.thumb_cache.clear()
        super().closeEvent(event)

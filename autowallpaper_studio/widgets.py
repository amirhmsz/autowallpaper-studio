"""Custom UI components for AutoWallpaper Studio."""

from __future__ import annotations

from PySide6.QtCore import (
    Property, QEasingCurve, QObject, QPropertyAnimation, QRectF, QRunnable,
    QSize, Qt, QThreadPool, QTimer, Signal, Slot
)
from PySide6.QtGui import (
    QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
)
from PySide6.QtWidgets import (
    QAbstractButton, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget
)
from PIL import Image

from .backend import WallpaperItem


class ToggleSwitch(QAbstractButton):
    """Animated modern pill toggle switch."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(46, 26)
        self.setCursor(Qt.PointingHandCursor)
        self._offset = 22.0 if checked else 4.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.InOutCubic)
        self.toggled.connect(self._animate)

    def get_offset(self) -> float:
        return self._offset

    def set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, get_offset, set_offset)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(22.0 if checked else 4.0)
        self._anim.start()

    def setCheckedNoAnim(self, checked: bool) -> None:
        if self.isChecked() == checked:
            return
        self.blockSignals(True)
        self.setChecked(checked)
        self._offset = 22.0 if checked else 4.0
        self.blockSignals(False)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            track_color = QColor("#2a3242")
        elif self.isChecked():
            track_color = QColor("#6366f1")
        else:
            track_color = QColor("#2c3548")

        p.setPen(Qt.NoPen)
        p.setBrush(track_color)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 13, 13)

        thumb_color = QColor("#ffffff") if self.isEnabled() else QColor("#6b7280")
        p.setBrush(thumb_color)
        p.drawEllipse(QRectF(self._offset, 4, 18, 18))
        p.end()


class RoundedImageWidget(QWidget):
    """Lightweight rounded-corner image preview with optional painter fade (no QGraphicsEffect)."""

    def __init__(self, radius: int = 12, cover: bool = True, parent: QWidget | None = None):
        super().__init__(parent)
        self._radius = radius
        self._cover = cover
        self._pixmap: QPixmap | None = None
        self._prev_pixmap: QPixmap | None = None
        self._alpha = 1.0
        self._placeholder = "No preview available"
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._anim: QPropertyAnimation | None = None

    def get_fade(self) -> float:
        return self._alpha

    def set_fade(self, val: float) -> None:
        self._alpha = val
        if val >= 0.99:
            self._prev_pixmap = None
        self.update()

    fade_alpha = Property(float, get_fade, set_fade)

    def set_pixmap(self, pixmap: QPixmap | None, animate: bool = False) -> None:
        if animate and pixmap is not None and not pixmap.isNull():
            self._prev_pixmap = self._pixmap
            self._pixmap = pixmap
            if self._anim is None:
                self._anim = QPropertyAnimation(self, b"fade_alpha", self)
                self._anim.setDuration(180)
                self._anim.setEasingCurve(QEasingCurve.OutCubic)
            self._anim.stop()
            self._alpha = 0.25
            self._anim.setStartValue(0.25)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            if self._anim is not None:
                self._anim.stop()
            self._prev_pixmap = None
            self._pixmap = pixmap
            self._alpha = 1.0
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def _draw_pm(self, p: QPainter, rect: QRectF, pm: QPixmap, opacity: float) -> None:
        pw, ph = pm.width(), pm.height()
        ww, wh = max(1, self.width()), max(1, self.height())
        scale = max(ww / pw, wh / ph) if self._cover else min(ww / pw, wh / ph)
        dw, dh = pw * scale, ph * scale
        dx = (ww - dw) / 2.0
        dy = (wh - dh) / 2.0
        p.setOpacity(opacity)
        p.drawPixmap(QRectF(dx, dy, dw, dh), pm, QRectF(0, 0, pw, ph))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, self._radius, self._radius)
        p.setClipPath(clip)

        p.fillRect(rect, QColor("#0c1018"))

        if self._prev_pixmap and not self._prev_pixmap.isNull() and self._alpha < 1.0:
            self._draw_pm(p, rect, self._prev_pixmap, 1.0)

        if self._pixmap and not self._pixmap.isNull():
            self._draw_pm(p, rect, self._pixmap, self._alpha)
        elif not self._prev_pixmap:
            p.setOpacity(1.0)
            p.setPen(QColor("#64748b"))
            p.drawText(rect, Qt.AlignCenter, self._placeholder)

        p.setOpacity(1.0)
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 20), 1))
        p.drawRoundedRect(rect, self._radius, self._radius)
        p.end()


class WallpaperCard(QFrame):
    """Gallery thumbnail card for a local wallpaper."""

    clicked = Signal(object)
    set_requested = Signal(object)

    def __init__(self, item: WallpaperItem, is_current: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.item = item
        self._is_current = is_current
        self.setObjectName("GalleryCard")
        self.setProperty("current", "true" if is_current else "false")
        self.setFixedSize(256, 212)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.thumb = RoundedImageWidget(radius=10, cover=True)
        self.thumb.setFixedHeight(134)
        self.thumb.set_placeholder("Loading…")
        layout.addWidget(self.thumb)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.name_lbl = QLabel()
        self.name_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #f0f6fc;")
        fm = QFontMetrics(self.name_lbl.font())
        self.name_lbl.setText(fm.elidedText(item.filename, Qt.ElideMiddle, 175))
        self.name_lbl.setToolTip(item.filename)
        title_row.addWidget(self.name_lbl, 1)

        self.set_btn = QPushButton("Set")
        self.set_btn.setObjectName("SecondaryButton")
        self.set_btn.setFixedHeight(24)
        self.set_btn.setStyleSheet(
            "padding: 2px 10px; font-size: 11px; border-radius: 7px;"
        )
        self.set_btn.clicked.connect(lambda: self.set_requested.emit(self.item))
        title_row.addWidget(self.set_btn)
        layout.addLayout(title_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        cat_lbl = QLabel(item.category)
        cat_lbl.setStyleSheet(
            "background: rgba(99,102,241,0.16); color: #a5b4fc; "
            "border-radius: 6px; padding: 2px 7px; font-size: 10px; font-weight: 600;"
        )
        meta_row.addWidget(cat_lbl)
        meta_row.addStretch()
        res_lbl = QLabel(item.resolution_text)
        res_lbl.setStyleSheet("color: #8b949e; font-size: 11px;")
        meta_row.addWidget(res_lbl)
        layout.addLayout(meta_row)

    def set_thumbnail(self, pixmap: QPixmap) -> None:
        self.thumb.set_pixmap(pixmap, animate=False)

    def set_is_current(self, current: bool) -> None:
        if self._is_current == current:
            return
        self._is_current = current
        self.setProperty("current", "true" if current else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_busy(self, busy: bool) -> None:
        self.set_btn.setEnabled(not busy)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.item)
        super().mouseReleaseEvent(event)


class CategoryCard(QFrame):
    """Category management card with live count, preview, and switch."""

    toggled_category = Signal(str, bool)

    def __init__(self, category: str, count: int, enabled: bool,
                 preview_pixmap: QPixmap | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.category = category
        self.setObjectName("SubCard")
        self.setMinimumHeight(96)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 16, 12)
        root.setSpacing(14)

        self.preview = RoundedImageWidget(radius=8, cover=True)
        self.preview.setFixedSize(96, 56)
        self.preview.set_placeholder(category[:2].upper())
        if preview_pixmap is not None:
            self.preview.set_pixmap(preview_pixmap, animate=False)
        root.addWidget(self.preview)

        info = QVBoxLayout()
        info.setSpacing(3)
        self.title_lbl = QLabel(category)
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 600; color: #f8fafc;")
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("MutedLabel")
        self.set_count(count)
        info.addStretch()
        info.addWidget(self.title_lbl)
        info.addWidget(self.count_lbl)
        info.addStretch()
        root.addLayout(info, 1)

        self.switch = ToggleSwitch(checked=enabled)
        self.switch.toggled.connect(lambda state: self.toggled_category.emit(self.category, state))
        root.addWidget(self.switch)

    def set_count(self, count: int) -> None:
        noun = "wallpaper" if count == 1 else "wallpapers"
        self.count_lbl.setText(f"{count} {noun} available")

    def set_enabled_state(self, enabled: bool) -> None:
        self.switch.setCheckedNoAnim(enabled)

    def set_preview(self, pixmap: QPixmap | None) -> None:
        if pixmap is not None:
            self.preview.set_pixmap(pixmap, animate=False)


class _PreviewLoadSignals(QObject):
    ready = Signal(object, object)  # (worker, QImage)


class _PreviewLoadWorker(QRunnable):
    """Load scaled preview image for PreviewDialog off the GUI thread."""

    def __init__(self, path):
        super().__init__()
        self.setAutoDelete(False)
        self.path = path
        self.signals = _PreviewLoadSignals()

    @Slot()
    def run(self) -> None:
        img = QImage()
        try:
            with Image.open(self.path) as im:
                if im.format == "JPEG":
                    im.draft("RGB", (1280, 720))
                if im.mode != "RGB":
                    im = im.convert("RGB")
                im.thumbnail((1280, 720), Image.Resampling.LANCZOS)
                data = im.tobytes("raw", "RGB")
                qimg = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888)
                img = qimg.copy()
        except Exception:
            img = QImage()
        try:
            self.signals.ready.emit(self, img)
        except RuntimeError:
            pass


class PreviewDialog(QDialog):
    """Lightbox modal preview for inspecting and applying a wallpaper."""

    set_wallpaper = Signal(object)
    open_location = Signal(object)

    def __init__(self, item: WallpaperItem, parent: QWidget | None = None):
        super().__init__(parent)
        self.item = item
        self._closed = False
        self._workers: set[QRunnable] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self.setWindowTitle(f"Preview — {item.filename}")
        self.resize(840, 560)
        self.setMinimumSize(620, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 18)
        root.setSpacing(14)

        self.preview = RoundedImageWidget(radius=14, cover=False)
        self.preview.set_placeholder("Loading high-resolution preview…")
        root.addWidget(self.preview, 1)

        footer = QHBoxLayout()
        footer.setSpacing(12)

        meta = QVBoxLayout()
        meta.setSpacing(2)
        fname = QLabel(item.filename)
        fname.setStyleSheet("font-size: 14px; font-weight: 600; color: #f8fafc;")
        details = QLabel(f"{item.category}  •  {item.resolution_text}  •  {item.size_text}")
        details.setObjectName("MutedLabel")
        meta.addWidget(fname)
        meta.addWidget(details)
        footer.addLayout(meta, 1)

        open_btn = QPushButton("Open Location")
        open_btn.setObjectName("SecondaryButton")
        open_btn.clicked.connect(lambda: self.open_location.emit(item.path))
        footer.addWidget(open_btn)

        apply_btn = QPushButton("Set as Wallpaper")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.clicked.connect(self._apply_and_close)
        footer.addWidget(apply_btn)

        root.addLayout(footer)

        worker = _PreviewLoadWorker(item.path)
        self._workers.add(worker)
        worker.signals.ready.connect(self._on_loaded, Qt.QueuedConnection)
        self._pool.start(worker)

    @Slot(object, object)
    def _on_loaded(self, worker: QRunnable, img: QImage) -> None:
        self._workers.discard(worker)
        if self._closed:
            return
        if not img.isNull():
            self.preview.set_pixmap(QPixmap.fromImage(img), animate=True)
        else:
            self.preview.set_placeholder("Failed to decode image")

    def done(self, result: int) -> None:
        self._closed = True
        self._pool.clear()
        self._pool.waitForDone(2000)
        for w in list(self._workers):
            try:
                w.signals.ready.disconnect(self._on_loaded)
            except Exception:
                pass
        self._workers.clear()
        super().done(result)

    def _apply_and_close(self) -> None:
        self.set_wallpaper.emit(self.item)
        self.accept()


class ToastBanner(QFrame):
    """Non-intrusive floating notification banner."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ToastBanner")
        self.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self.label = QLabel()
        self.label.setStyleSheet("font-size: 12px; font-weight: 500; color: #f8fafc;")
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, message: str, kind: str = "info", duration_ms: int = 3500) -> None:
        if self.property("kind") != kind:
            self.setProperty("kind", kind)
            self.style().unpolish(self)
            self.style().polish(self)
        self.label.setText(message)
        self.adjustSize()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

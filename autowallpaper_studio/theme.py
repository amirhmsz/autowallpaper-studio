"""Modern dark theme tokens and QSS stylesheet for AutoWallpaper Studio."""

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0b0f17;
    color: #e6edf3;
    font-family: "Ubuntu", "Cantarell", "Inter", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e6edf3;
}

QFrame#Sidebar {
    background-color: #0f1420;
    border-right: 1px solid rgba(255, 255, 255, 0.07);
}

QLabel#BrandTitle {
    font-size: 16px;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: -0.2px;
}

QLabel#BrandSubtitle {
    font-size: 11px;
    color: #7d8590;
}

QPushButton#NavButton {
    background-color: transparent;
    color: #9ba3b0;
    border: none;
    border-radius: 10px;
    padding: 10px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #f0f6fc;
}

QPushButton#NavButton[active="true"] {
    background-color: rgba(99, 102, 241, 0.18);
    color: #a5b4fc;
    font-weight: 600;
    border: 1px solid rgba(129, 140, 248, 0.28);
}

QLabel#PageTitle {
    font-size: 22px;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: -0.3px;
}

QLabel#PageSubtitle {
    font-size: 13px;
    color: #8b949e;
}

QFrame#Card {
    background-color: #131926;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 16px;
}

QFrame#SubCard {
    background-color: #182030;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
}

QFrame#GalleryCard {
    background-color: #131926;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 14px;
}

QFrame#GalleryCard:hover {
    background-color: #182031;
    border: 1px solid rgba(129, 140, 248, 0.45);
}

QFrame#GalleryCard[current="true"] {
    border: 1.5px solid #6366f1;
    background-color: #171f33;
}

QLabel#SectionHeader {
    font-size: 15px;
    font-weight: 600;
    color: #f0f6fc;
}

QLabel#MutedLabel {
    color: #8b949e;
    font-size: 12px;
}

QLabel#BigValue {
    font-size: 24px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#PillBadge {
    background-color: rgba(99, 102, 241, 0.18);
    color: #a5b4fc;
    border: 1px solid rgba(129, 140, 248, 0.25);
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#StatusPill[state="running"] {
    background-color: rgba(34, 197, 94, 0.16);
    color: #4ade80;
    border: 1px solid rgba(34, 197, 94, 0.32);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#StatusPill[state="paused"] {
    background-color: rgba(245, 158, 11, 0.16);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.32);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#StatusPill[state="stopped"] {
    background-color: rgba(239, 68, 68, 0.16);
    color: #f87171;
    border: 1px solid rgba(239, 68, 68, 0.32);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#PrimaryButton {
    background-color: #6366f1;
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 9px 16px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton#PrimaryButton:hover {
    background-color: #5558e6;
}

QPushButton#PrimaryButton:pressed {
    background-color: #4f46e5;
}

QPushButton#PrimaryButton:disabled {
    background-color: #323750;
    color: #7d8590;
}

QPushButton#SecondaryButton {
    background-color: #1e2638;
    color: #e6edf3;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    padding: 9px 15px;
    font-weight: 500;
    font-size: 13px;
}

QPushButton#SecondaryButton:hover {
    background-color: #252f45;
    border: 1px solid rgba(255, 255, 255, 0.18);
}

QPushButton#DangerButton {
    background-color: rgba(239, 68, 68, 0.15);
    color: #fca5a5;
    border: 1px solid rgba(239, 68, 68, 0.3);
    border-radius: 10px;
    padding: 9px 15px;
    font-weight: 600;
}

QPushButton#DangerButton:hover {
    background-color: rgba(239, 68, 68, 0.25);
}

QPushButton#ChipButton {
    background-color: #182030;
    color: #9ba3b0;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#ChipButton:hover {
    background-color: #202a40;
    color: #f0f6fc;
}

QPushButton#ChipButton:checked {
    background-color: #6366f1;
    color: #ffffff;
    border: 1px solid #818cf8;
    font-weight: 600;
}

QPushButton#PresetButton {
    background-color: #182030;
    color: #cbd5e1;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 10px 14px;
    font-weight: 500;
}

QPushButton#PresetButton:hover {
    background-color: #202b40;
}

QPushButton#PresetButton:checked {
    background-color: rgba(99, 102, 241, 0.22);
    color: #a5b4fc;
    border: 1.5px solid #6366f1;
    font-weight: 600;
}

QLineEdit, QDoubleSpinBox, QSpinBox, QPlainTextEdit {
    background-color: #0e131d;
    color: #e6edf3;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    padding: 7px 12px;
    selection-background-color: #6366f1;
}

QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border: 1px solid #6366f1;
}

QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 0;
}

QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.15);
    border-radius: 4px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.28);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: none;
}

QFrame#ToastBanner {
    background-color: #1c2436;
    border: 1px solid rgba(129, 140, 248, 0.4);
    border-radius: 12px;
}

QFrame#ToastBanner[kind="error"] {
    background-color: #2b181d;
    border: 1px solid rgba(239, 68, 68, 0.55);
}

QFrame#ToastBanner[kind="success"] {
    background-color: #14261f;
    border: 1px solid rgba(34, 197, 94, 0.45);
}
"""

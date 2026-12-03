"""Modern Linear / Raycast Pro Dark and Light Qt stylesheets for iPhone Pull."""

LINEAR_DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #09090b;
    color: #fafafa;
    font-family: "Inter", "Segoe UI", "SF Pro Text", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #fafafa;
}

/* Structural Chrome */
QFrame#HeaderBar {
    background-color: #0e0e11;
    border-bottom: 1px solid #222229;
}

QFrame#Sidebar {
    background-color: #0e0e11;
    border-right: 1px solid #222229;
}

QFrame#TransferDock {
    background-color: #0e0e11;
    border-top: 1px solid #222229;
}

QFrame#Card {
    background-color: #141418;
    border: 1px solid #23232b;
    border-radius: 8px;
}

QFrame#SegmentedBar {
    background-color: #09090b;
    border: 1px solid #23232b;
    border-radius: 7px;
}

/* Typography */
QLabel#AppTitle {
    font-size: 16px;
    font-weight: 700;
    color: #fafafa;
    letter-spacing: -0.2px;
}

QLabel#SectionTitle {
    font-size: 16px;
    font-weight: 600;
    color: #fafafa;
    letter-spacing: -0.2px;
}

QLabel#MutedText {
    color: #8a8a98;
    font-size: 12px;
}

QLabel#KbdHint {
    color: #6b6b7a;
    font-size: 11px;
    font-family: "Cascadia Code", "Consolas", "SF Mono", monospace;
}

QLabel#BadgeInfo {
    background-color: #18181f;
    color: #a5b4fc;
    border: 1px solid #2b2b38;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeWarn {
    background-color: #271b07;
    color: #fbbf24;
    border: 1px solid #593b0b;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeDanger {
    background-color: #2c0b13;
    color: #fda4af;
    border: 1px solid #6b172a;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeSafe {
    background-color: #07261c;
    color: #6ee7b7;
    border: 1px solid #124c38;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

/* Sidebar Navigation */
QPushButton#NavButton {
    text-align: left;
    padding: 8px 11px;
    border: 1px solid transparent;
    border-radius: 6px;
    background-color: transparent;
    color: #9e9eae;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #191920;
    color: #fafafa;
}

QPushButton#NavButton[active="true"] {
    background-color: #1c1d33;
    color: #a5b4fc;
    font-weight: 600;
    border: 1px solid #353766;
}

/* Filter Chips */
QPushButton#ChipButton {
    background-color: #141418;
    color: #9e9eae;
    border: 1px solid #24242e;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#ChipButton:hover {
    background-color: #1d1d24;
    border-color: #363646;
    color: #fafafa;
}

QPushButton#ChipButton[active="true"] {
    background-color: #6366f1;
    border-color: #818cf8;
    color: #ffffff;
    font-weight: 600;
}

/* Segmented Mode & View Buttons */
QPushButton#SegButton {
    background-color: transparent;
    color: #8a8a98;
    border: none;
    border-radius: 5px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#SegButton:hover {
    color: #fafafa;
    background-color: #191920;
}

QPushButton#SegButton[segState="copy"] {
    background-color: #6366f1;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#SegButton[segState="move"] {
    background-color: #f59e0b;
    color: #09090b;
    font-weight: 700;
}

QPushButton#SegButton[segState="delete"] {
    background-color: #e11d48;
    color: #ffffff;
    font-weight: 700;
}

QPushButton#SegButton[segState="active"] {
    background-color: #24242e;
    color: #fafafa;
    font-weight: 600;
}

/* Standard Buttons */
QPushButton {
    background-color: #141418;
    color: #e4e4ec;
    border: 1px solid #262630;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #1e1e26;
    border-color: #383848;
}

QPushButton:pressed {
    background-color: #0e0e12;
}

QPushButton:disabled {
    background-color: #0f0f13;
    color: #464652;
    border-color: #1b1b22;
}

QPushButton#PrimaryButton {
    background-color: #6366f1;
    color: #ffffff;
    border: 1px solid #818cf8;
    font-weight: 600;
    padding: 7px 16px;
}

QPushButton#PrimaryButton:hover {
    background-color: #4f46e5;
}

QPushButton#PrimaryButton:disabled {
    background-color: #272852;
    color: #818cf8;
    border-color: #272852;
}

QPushButton#WarnButton {
    background-color: #f59e0b;
    color: #09090b;
    border: 1px solid #fbbf24;
    font-weight: 700;
    padding: 7px 16px;
}

QPushButton#WarnButton:hover {
    background-color: #d97706;
    color: #ffffff;
}

QPushButton#WarnButton:disabled {
    background-color: #473311;
    color: #a17936;
    border-color: #473311;
}

QPushButton#DangerButton {
    background-color: #e11d48;
    color: #ffffff;
    border: 1px solid #f43f5e;
    font-weight: 700;
    padding: 7px 16px;
}

QPushButton#DangerButton:hover {
    background-color: #be123c;
}

QPushButton#DangerButton:disabled {
    background-color: #4c1120;
    color: #fda4af;
    border-color: #4c1120;
}

QPushButton#DemoButton[active="true"] {
    background-color: #4f46e5;
    color: #ffffff;
    border: 1px solid #818cf8;
    font-weight: 600;
}

/* Inputs & Combos */
QLineEdit, QComboBox {
    background-color: #111115;
    color: #fafafa;
    border: 1px solid #262630;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #6366f1;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #141418;
    color: #fafafa;
    border: 1px solid #2e2e3b;
    selection-background-color: #6366f1;
    selection-color: #ffffff;
}

/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #d4d4df;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3f3f4e;
    background-color: #111115;
}

QCheckBox::indicator:checked {
    background-color: #6366f1;
    border-color: #818cf8;
}

/* Table & Photo Grid ListView */
QTableWidget, QListView#PhotoGrid {
    background-color: #09090b;
    alternate-background-color: #0e0e12;
    gridline-color: #1c1c23;
    border: 1px solid #1f1f27;
    border-radius: 8px;
    selection-background-color: #232550;
    selection-color: #ffffff;
    outline: none;
}

QTableWidget::item {
    padding: 5px 8px;
}

QHeaderView::section {
    background-color: #0e0e11;
    color: #7c7c8c;
    border: none;
    border-bottom: 1px solid #222229;
    border-right: 1px solid #1a1a21;
    padding: 6px 9px;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
}

/* Progress Bars */
QProgressBar {
    background-color: #18181f;
    border: 1px solid #262630;
    border-radius: 4px;
    text-align: center;
    color: #fafafa;
    font-weight: 600;
    font-size: 11px;
    min-height: 16px;
}

QProgressBar::chunk {
    background-color: #6366f1;
    border-radius: 3px;
}

QProgressBar#StorageBar {
    min-height: 7px;
    max-height: 7px;
    border-radius: 3px;
    border: none;
    background-color: #23232c;
}

QProgressBar#StorageBar::chunk {
    background-color: #6366f1;
    border-radius: 3px;
}

QProgressBar#StorageBar[high="true"]::chunk {
    background-color: #f43f5e;
}

/* Transfer Log */
QPlainTextEdit#TransferLog {
    background-color: #070709;
    color: #c4c4d4;
    border: 1px solid #222229;
    border-radius: 6px;
    font-family: "Cascadia Code", "Consolas", "SF Mono", monospace;
    font-size: 12px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #2b2b36;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #464658;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""

LINEAR_LIGHT_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #f4f4f6;
    color: #18181b;
    font-family: "Inter", "Segoe UI", "SF Pro Text", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #18181b;
}

QFrame#HeaderBar {
    background-color: #ffffff;
    border-bottom: 1px solid #e4e4e7;
}

QFrame#Sidebar {
    background-color: #fafafa;
    border-right: 1px solid #e4e4e7;
}

QFrame#TransferDock {
    background-color: #ffffff;
    border-top: 1px solid #e4e4e7;
}

QFrame#Card {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 8px;
}

QFrame#SegmentedBar {
    background-color: #f4f4f6;
    border: 1px solid #e4e4e7;
    border-radius: 7px;
}

QLabel#AppTitle {
    font-size: 16px;
    font-weight: 700;
    color: #09090b;
}

QLabel#SectionTitle {
    font-size: 16px;
    font-weight: 600;
    color: #09090b;
}

QLabel#MutedText {
    color: #71717a;
    font-size: 12px;
}

QLabel#KbdHint {
    color: #71717a;
    font-size: 11px;
    font-family: "Cascadia Code", "Consolas", "SF Mono", monospace;
}

QLabel#BadgeInfo {
    background-color: #eef2ff;
    color: #4338ca;
    border: 1px solid #c7d2fe;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeWarn {
    background-color: #fffbeb;
    color: #b45309;
    border: 1px solid #fde68a;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeDanger {
    background-color: #fff1f2;
    color: #be123c;
    border: 1px solid #fecdd3;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeSafe {
    background-color: #ecfdf5;
    color: #047857;
    border: 1px solid #a7f3d0;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#NavButton {
    text-align: left;
    padding: 8px 11px;
    border: 1px solid transparent;
    border-radius: 6px;
    background-color: transparent;
    color: #52525b;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #f4f4f5;
    color: #09090b;
}

QPushButton#NavButton[active="true"] {
    background-color: #eef2ff;
    color: #4338ca;
    font-weight: 600;
    border: 1px solid #c7d2fe;
}

QPushButton#ChipButton {
    background-color: #ffffff;
    color: #52525b;
    border: 1px solid #d4d4d8;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#ChipButton:hover {
    background-color: #f4f4f5;
    color: #09090b;
}

QPushButton#ChipButton[active="true"] {
    background-color: #4f46e5;
    border-color: #4f46e5;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#SegButton {
    background-color: transparent;
    color: #52525b;
    border: none;
    border-radius: 5px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#SegButton:hover {
    color: #09090b;
    background-color: #e4e4e7;
}

QPushButton#SegButton[segState="copy"] {
    background-color: #4f46e5;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#SegButton[segState="move"] {
    background-color: #d97706;
    color: #ffffff;
    font-weight: 700;
}

QPushButton#SegButton[segState="delete"] {
    background-color: #e11d48;
    color: #ffffff;
    font-weight: 700;
}

QPushButton#SegButton[segState="active"] {
    background-color: #ffffff;
    color: #09090b;
    border: 1px solid #d4d4d8;
    font-weight: 600;
}

QPushButton {
    background-color: #ffffff;
    color: #18181b;
    border: 1px solid #d4d4d8;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #f4f4f5;
    border-color: #a1a1aa;
}

QPushButton:disabled {
    background-color: #f4f4f5;
    color: #a1a1aa;
    border-color: #e4e4e7;
}

QPushButton#PrimaryButton {
    background-color: #4f46e5;
    color: #ffffff;
    border: 1px solid #4f46e5;
    font-weight: 600;
    padding: 7px 16px;
}

QPushButton#PrimaryButton:hover {
    background-color: #4338ca;
}

QPushButton#WarnButton {
    background-color: #d97706;
    color: #ffffff;
    border: 1px solid #d97706;
    font-weight: 700;
    padding: 7px 16px;
}

QPushButton#WarnButton:hover {
    background-color: #b45309;
}

QPushButton#DangerButton {
    background-color: #e11d48;
    color: #ffffff;
    border: 1px solid #e11d48;
    font-weight: 700;
    padding: 7px 16px;
}

QPushButton#DangerButton:hover {
    background-color: #be123c;
}

QPushButton#DemoButton[active="true"] {
    background-color: #4f46e5;
    color: #ffffff;
    border: 1px solid #4f46e5;
    font-weight: 600;
}

QLineEdit, QComboBox {
    background-color: #ffffff;
    color: #18181b;
    border: 1px solid #d4d4d8;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #4f46e5;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #18181b;
    border: 1px solid #d4d4d8;
    selection-background-color: #4f46e5;
    selection-color: #ffffff;
}

QCheckBox {
    spacing: 8px;
    color: #27272a;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #a1a1aa;
    background-color: #ffffff;
}

QCheckBox::indicator:checked {
    background-color: #4f46e5;
    border-color: #4f46e5;
}

QTableWidget, QListView#PhotoGrid {
    background-color: #ffffff;
    alternate-background-color: #fafafa;
    gridline-color: #f4f4f5;
    border: 1px solid #e4e4e7;
    border-radius: 8px;
    selection-background-color: #eef2ff;
    selection-color: #18181b;
    outline: none;
}

QTableWidget::item {
    padding: 5px 8px;
}

QHeaderView::section {
    background-color: #fafafa;
    color: #71717a;
    border: none;
    border-bottom: 1px solid #e4e4e7;
    border-right: 1px solid #f4f4f5;
    padding: 6px 9px;
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
}

QProgressBar {
    background-color: #e4e4e7;
    border: 1px solid #d4d4d8;
    border-radius: 4px;
    text-align: center;
    color: #18181b;
    font-weight: 600;
    font-size: 11px;
    min-height: 16px;
}

QProgressBar::chunk {
    background-color: #4f46e5;
    border-radius: 3px;
}

QProgressBar#StorageBar {
    min-height: 7px;
    max-height: 7px;
    border-radius: 3px;
    border: none;
    background-color: #e4e4e7;
}

QProgressBar#StorageBar::chunk {
    background-color: #4f46e5;
    border-radius: 3px;
}

QProgressBar#StorageBar[high="true"]::chunk {
    background-color: #e11d48;
}

QPlainTextEdit#TransferLog {
    background-color: #fafafa;
    color: #27272a;
    border: 1px solid #e4e4e7;
    border-radius: 6px;
    font-family: "Cascadia Code", "Consolas", "SF Mono", monospace;
    font-size: 12px;
}

QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #d4d4d8;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #a1a1aa;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""

# Backward-compatible alias for existing imports
DARK_STYLESHEET = LINEAR_DARK_STYLESHEET

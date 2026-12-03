"""Modern dark stylesheet for PocketPull."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0b1120;
    color: #e2e8f0;
    font-family: "Segoe UI", "SF Pro Text", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e2e8f0;
}

/* Header & Panels */
QFrame#HeaderBar {
    background-color: #111827;
    border-bottom: 1px solid #1f2937;
}

QFrame#Sidebar {
    background-color: #0f172a;
    border-right: 1px solid #1e293b;
}

QFrame#TransferDock {
    background-color: #111827;
    border-top: 1px solid #1f2937;
}

QFrame#Card {
    background-color: #111827;
    border: 1px solid #1f2937;
    border-radius: 10px;
}

/* Typography */
QLabel#AppTitle {
    font-size: 18px;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: 0.3px;
}

QLabel#SectionTitle {
    font-size: 17px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#MutedText {
    color: #94a3b8;
    font-size: 12px;
}

QLabel#BadgeInfo {
    background-color: #1e293b;
    color: #93c5fd;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeDanger {
    background-color: #450a0a;
    color: #fca5a5;
    border: 1px solid #991b1b;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#BadgeSafe {
    background-color: #052e16;
    color: #86efac;
    border: 1px solid #166534;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}

/* Sidebar Navigation Buttons */
QPushButton#NavButton {
    text-align: left;
    padding: 10px 14px;
    border: 1px solid transparent;
    border-radius: 8px;
    background-color: transparent;
    color: #cbd5e1;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#NavButton:hover {
    background-color: #1e293b;
    color: #f8fafc;
}

QPushButton#NavButton[active="true"] {
    background-color: #1d4ed8;
    color: #ffffff;
    font-weight: 600;
    border: 1px solid #3b82f6;
}

/* Standard Buttons */
QPushButton {
    background-color: #1e293b;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 13px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #334155;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0f172a;
}

QPushButton:disabled {
    background-color: #111827;
    color: #475569;
    border-color: #1e293b;
}

QPushButton#PrimaryButton {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #3b82f6;
    font-weight: 600;
    padding: 8px 18px;
}

QPushButton#PrimaryButton:hover {
    background-color: #1d4ed8;
}

QPushButton#PrimaryButton:disabled {
    background-color: #1e3a8a;
    color: #93c5fd;
    border-color: #1e3a8a;
}

QPushButton#DangerButton {
    background-color: #dc2626;
    color: #ffffff;
    border: 1px solid #ef4444;
    font-weight: 700;
    padding: 8px 18px;
}

QPushButton#DangerButton:hover {
    background-color: #b91c1c;
}

QPushButton#DangerButton:disabled {
    background-color: #7f1d1d;
    color: #fca5a5;
    border-color: #7f1d1d;
}

QPushButton#DemoButton[active="true"] {
    background-color: #7c3aed;
    color: #ffffff;
    border: 1px solid #8b5cf6;
    font-weight: 600;
}

/* Inputs & Combos */
QLineEdit, QComboBox {
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #3b82f6;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #0f172a;
    color: #f1f5f9;
    border: 1px solid #334155;
    selection-background-color: #2563eb;
}

/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #e2e8f0;
}

QCheckBox#DeleteCheckBox {
    font-weight: 600;
    color: #fde68a;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0f172a;
}

QCheckBox::indicator:checked {
    background-color: #2563eb;
    border-color: #3b82f6;
}

QCheckBox#DeleteCheckBox::indicator:checked {
    background-color: #dc2626;
    border-color: #ef4444;
}

/* Table */
QTableWidget {
    background-color: #0b1120;
    alternate-background-color: #0f172a;
    gridline-color: #1e293b;
    border: 1px solid #1e293b;
    border-radius: 8px;
    selection-background-color: #1e3a8a;
    selection-color: #ffffff;
}

QTableWidget::item {
    padding: 6px 8px;
}

QHeaderView::section {
    background-color: #111827;
    color: #94a3b8;
    border: none;
    border-bottom: 1px solid #1f2937;
    border-right: 1px solid #1f2937;
    padding: 7px 10px;
    font-weight: 600;
    font-size: 12px;
}

/* Progress Bar */
QProgressBar {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    text-align: center;
    color: #f8fafc;
    font-weight: 600;
    min-height: 18px;
}

QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}

/* Log Area */
QPlainTextEdit#TransferLog {
    background-color: #070b14;
    color: #cbd5e1;
    border: 1px solid #1e293b;
    border-radius: 6px;
    font-family: "Cascadia Code", "Consolas", "SF Mono", monospace;
    font-size: 12px;
}

/* Scrollbars */
QScrollBar:vertical {
    background: #0b1120;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #475569;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""

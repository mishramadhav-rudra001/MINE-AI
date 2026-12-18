"""Dark futuristic blue/purple theme stylesheet for MEERANVI AI."""

DARK_FUTURISTIC_QSS = """
QMainWindow, QWidget#RootWindow {
    background-color: #070B14;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
}

QFrame#Sidebar {
    background-color: #0B1120;
    border-right: 1px solid #1E293B;
}

QFrame#TopBar {
    background-color: #0B1120;
    border-bottom: 1px solid #1E293B;
}

QFrame#Card, QGroupBox {
    background-color: #0F172A;
    border: 1px solid #1E293B;
    border-radius: 12px;
}

QGroupBox {
    margin-top: 12px;
    padding-top: 14px;
    font-weight: 600;
    color: #38BDF8;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}

QPushButton {
    background-color: #16223B;
    color: #E2E8F0;
    border: 1px solid #2A3B5C;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #1E2F52;
    border-color: #38BDF8;
}

QPushButton:pressed {
    background-color: #0EA5E9;
    color: #070B14;
}

QPushButton#NavButton {
    background-color: transparent;
    border: 1px solid transparent;
    text-align: left;
    padding: 10px 14px;
    border-radius: 10px;
    color: #94A3B8;
    font-size: 13px;
}

QPushButton#NavButton:hover {
    background-color: #131D33;
    color: #E2E8F0;
}

QPushButton#NavButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(14,165,233,0.22), stop:1 rgba(139,92,246,0.22));
    border: 1px solid rgba(56,189,248,0.55);
    color: #F8FAFC;
}

QPushButton#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284C7, stop:1 #7C3AED);
    border: 1px solid #38BDF8;
    color: #FFFFFF;
}

QPushButton#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0EA5E9, stop:1 #8B5CF6);
}

QPushButton#MicButton {
    background-color: #131F38;
    border: 1px solid #8B5CF6;
    color: #DDD6FE;
}

QPushButton#MicButton:checked, QPushButton#MicButton:pressed {
    background-color: #6D28D9;
    border-color: #38BDF8;
    color: #FFFFFF;
}

QPushButton#EmergencyStop {
    background-color: #7F1D1D;
    border: 1px solid #EF4444;
    color: #FEE2E2;
    font-weight: 700;
    padding: 7px 16px;
}

QPushButton#EmergencyStop:hover {
    background-color: #B91C1C;
    border-color: #FCA5A5;
}

QPushButton#EmergencyStop:checked {
    background-color: #DC2626;
    color: #FFFFFF;
}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background-color: #090F1D;
    border: 1px solid #24324D;
    border-radius: 8px;
    padding: 7px 10px;
    color: #F1F5F9;
    selection-background-color: #6D28D9;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border-color: #38BDF8;
}

QProgressBar {
    background-color: #090F1D;
    border: 1px solid #1E293B;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    font-size: 11px;
    color: #E2E8F0;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0EA5E9, stop:1 #8B5CF6);
    border-radius: 5px;
}

QTableWidget {
    background-color: #090F1D;
    alternate-background-color: #0E1628;
    border: 1px solid #1E293B;
    border-radius: 8px;
    gridline-color: #1E293B;
}

QHeaderView::section {
    background-color: #111A2E;
    color: #38BDF8;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #1E293B;
    font-weight: 600;
}

QTabWidget::pane {
    border: 1px solid #1E293B;
    border-radius: 10px;
    background-color: #0B1120;
}

QTabBar::tab {
    background-color: #0F172A;
    border: 1px solid #1E293B;
    padding: 8px 16px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    color: #94A3B8;
}

QTabBar::tab:selected {
    background-color: #16223B;
    border-color: #38BDF8;
    color: #F8FAFC;
}

QScrollBar:vertical {
    background: #090F1D;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #2A3B5C;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #38BDF8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

"""MOA Unified Dark AI-OS Theme."""

MOA_DARK_QSS = """
QMainWindow, QDialog, QWidget {
    background-color: #0B0E14;
    color: #E6EDF3;
    font-family: "Segoe UI", "Malgun Gothic", sans-serif;
    font-size: 13px;
}
QFrame#Sidebar {
    background-color: #10151F;
    border-right: 1px solid #1E293B;
}
QLabel#BrandTitle {
    font-size: 22px;
    font-weight: 700;
    color: #38BDF8;
    letter-spacing: 2px;
}
QLabel#BrandSubtitle {
    font-size: 11px;
    color: #94A3B8;
}
QLabel#SectionTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
    padding-bottom: 4px;
}
QFrame#Card {
    background-color: #141B26;
    border: 1px solid #1F2A3C;
    border-radius: 12px;
    padding: 12px;
}
QPushButton#NavButton {
    background-color: transparent;
    color: #CBD5E1;
    text-align: left;
    padding: 11px 16px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#NavButton:hover {
    background-color: #1A2332;
    color: #FFFFFF;
}
QPushButton#NavButton[active="true"] {
    background-color: #172A45;
    color: #38BDF8;
    border-left: 3px solid #38BDF8;
    font-weight: 700;
}
QPushButton {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}
QPushButton:hover { background-color: #2563EB; }
QPushButton#SecondaryButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
}
QPushButton#SecondaryButton:hover { background-color: #293548; }
QPushButton#EmergencyStop {
    background-color: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #EF4444;
    border-radius: 10px;
    padding: 10px;
    font-weight: 700;
}
QPushButton#EmergencyStop:hover { background-color: #DC2626; }
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0F1520;
    color: #F1F5F9;
    border: 1px solid #263348;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: #2563EB;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus { border: 1px solid #38BDF8; }
QTableWidget, QListWidget {
    background-color: #101622;
    border: 1px solid #1E293B;
    border-radius: 10px;
    gridline-color: #1E293B;
    alternate-background-color: #131B29;
}
QHeaderView::section {
    background-color: #161F2E;
    color: #94A3B8;
    padding: 8px;
    border: none;
    border-bottom: 1px solid #263348;
    font-weight: 600;
}
QProgressBar {
    background-color: #161F2E;
    border: 1px solid #263348;
    border-radius: 6px;
    text-align: center;
    color: #F8FAFC;
    height: 18px;
}
QProgressBar::chunk { background-color: #38BDF8; border-radius: 5px; }
QCheckBox { spacing: 8px; color: #CBD5E1; }
"""

"""Qt binding compatibility for the modern and Windows 8.1 builds.

The default build uses PySide6/Qt 6. The legacy Windows 8.1 build installs
PySide2/Qt 5. This module selects whichever binding is installed.
"""
try:
    from PySide6.QtCore import QObject, QThread, Signal
    from PySide6.QtWidgets import (
        QApplication, QFileDialog, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
        QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
        QPushButton, QTabWidget, QVBoxLayout, QWidget,
    )
    QT_BINDING = "PySide6"
except ImportError:
    from PySide2.QtCore import QObject, QThread, Signal
    from PySide2.QtWidgets import (
        QApplication, QFileDialog, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
        QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
        QPushButton, QTabWidget, QVBoxLayout, QWidget,
    )
    QT_BINDING = "PySide2"

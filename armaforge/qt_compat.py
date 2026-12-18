"""Qt binding compatibility for the modern and Windows 8.1 builds.

The default build uses PySide6/Qt 6. The legacy Windows 8.1 build installs
PySide2/Qt 5. The adapter keeps the QApplication event-loop API consistent.
"""
try:
    from PySide6.QtCore import QObject, QThread, Signal
    from PySide6.QtWidgets import (
        QApplication, QFileDialog, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
        QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
        QPushButton, QTabWidget, QVBoxLayout, QScrollArea, QWidget,
    )
    QT_BINDING = "PySide6"
except ImportError:
    from PySide2.QtCore import QObject, QThread, Signal
    from PySide2.QtWidgets import (
        QApplication as _QApplication, QFileDialog, QCheckBox, QComboBox, QFormLayout,
        QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
        QProgressBar, QPushButton, QTabWidget, QVBoxLayout, QScrollArea, QWidget,
    )

    class QApplication(_QApplication):
        """Expose the Qt 6 exec() spelling on PySide2 / Qt 5."""
        def exec(self):
            return self.exec_()

    QT_BINDING = "PySide2"

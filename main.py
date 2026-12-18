from __future__ import annotations

import sys

from armaforge.ui import MainWindow, main as run_ui


def main() -> int:
    if "--smoke-test" in sys.argv:
        from armaforge.qt_compat import QApplication

        app = QApplication([])
        window = MainWindow()
        window.close()
        return 0
    return run_ui()


if __name__ == "__main__":
    raise SystemExit(main())

"""GUI application entry point for PocketPull."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtWidgets import QApplication

from pocketpull import __app_name__, __version__
from pocketpull.gui.main_window import MainWindow
from pocketpull.gui.theme import DARK_STYLESHEET


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pocketpull",
        description=f"{__app_name__} v{__version__} — Open-source iPhone file extractor & cleaner",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Start directly in sandboxed Demo Mode with a virtual iPhone",
    )
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow(start_demo=args.demo)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

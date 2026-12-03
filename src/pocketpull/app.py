"""GUI application entry point for iPhone Pull."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from pocketpull import __app_name__, __version__
from pocketpull.core.resources import get_asset_path
from pocketpull.gui.main_window import MainWindow
from pocketpull.gui.theme import LINEAR_DARK_STYLESHEET


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="iphone-pull",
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
    app.setStyleSheet(LINEAR_DARK_STYLESHEET)

    icon_path = get_asset_path("iphonepull.ico") or get_asset_path("iphonepull.png")
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow(start_demo=args.demo)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

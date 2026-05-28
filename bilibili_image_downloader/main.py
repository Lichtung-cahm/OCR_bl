import sys

from PySide6.QtWidgets import QApplication

from .app import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Bilibili Image Downloader")
    app.setOrganizationName("Codex")

    window = MainWindow()
    window.resize(1120, 760)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

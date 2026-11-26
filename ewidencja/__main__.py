"""Punkt wejścia: python -m ewidencja [--tray]"""
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from ewidencja import APP_NAME
from ewidencja.db import Database
from ewidencja.main_window import MainWindow
from ewidencja.widgets import app_icon


def main() -> int:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EwidencjaTerminow.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    QLocale.setDefault(QLocale(QLocale.Polish, QLocale.Poland))
    translator = QTranslator(app)
    if translator.load("qtbase_pl", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)

    db = Database()
    lock = QLockFile(str(db.data_dir / "app.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, "Program jest już uruchomiony (sprawdź ikonę w zasobniku).")
        return 0
    win = MainWindow(db, start_hidden="--tray" in sys.argv)
    code = app.exec()
    del win
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())

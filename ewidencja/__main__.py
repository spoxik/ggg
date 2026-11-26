"""Punkt wejścia: python -m ewidencja [--tray]"""
import sqlite3
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, QTranslator
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ewidencja import APP_NAME
from ewidencja.config import LocalConfig, configured_data_dir, local_dir
from ewidencja.db import Database
from ewidencja.main_window import MainWindow, restart_process
from ewidencja.widgets import app_icon


def open_database(cfg: LocalConfig):
    """Łączy z bazą; przy niedostępnym folderze sieciowym pozwala ponowić lub wybrać inny."""
    while True:
        data_dir = configured_data_dir(cfg)
        try:
            return Database(data_dir)
        except (OSError, sqlite3.Error) as e:
            box = QMessageBox()
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(APP_NAME)
            box.setText(f"Nie można otworzyć bazy danych w folderze:\n{data_dir}")
            box.setInformativeText(f"Sprawdź połączenie z siecią / serwerem.\n\nSzczegóły: {e}")
            retry = box.addButton("Spróbuj ponownie", QMessageBox.AcceptRole)
            choose = box.addButton("Wybierz inny folder…", QMessageBox.ActionRole)
            local = box.addButton("Użyj bazy lokalnej", QMessageBox.ActionRole)
            box.addButton("Zakończ", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is retry:
                continue
            if clicked is choose:
                d = QFileDialog.getExistingDirectory(None, "Folder bazy danych")
                if d:
                    cfg.set("data_dir", d)
                continue
            if clicked is local:
                cfg.set("data_dir", str(local_dir()))
                continue
            return None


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

    # blokada jednej instancji – lokalnie na tym komputerze (nie w folderze sieciowym)
    lock = QLockFile(str(Path(tempfile.gettempdir()) / "ewidencja_terminow.lock"))
    if not lock.tryLock(15000 if "--restart" in sys.argv else 100):
        QMessageBox.information(None, APP_NAME, "Program jest już uruchomiony (sprawdź ikonę w zasobniku).")
        return 0

    cfg = LocalConfig()
    db = open_database(cfg)
    if db is None:
        return 0
    win = MainWindow(db, cfg, start_hidden="--tray" in sys.argv)
    code = app.exec()
    restart = win._restart_requested
    db.close()
    lock.unlock()
    if restart:
        restart_process()
    return code


if __name__ == "__main__":
    sys.exit(main())

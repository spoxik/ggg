"""Lokalna konfiguracja komputera (lokalizacja bazy, ustawienia stanowiska)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def is_portable() -> bool:
    return (exe_dir() / "portable.txt").exists()


def local_dir() -> Path:
    """Folder lokalny tego komputera (konfiguracja; domyślnie także dane)."""
    if is_portable():
        base = exe_dir() / "dane"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home())) / "EwidencjaTerminow"
    else:
        base = Path.home() / ".ewidencja_terminow"
    base.mkdir(parents=True, exist_ok=True)
    return base


class LocalConfig:
    """Ustawienia zapisywane lokalnie (nie w bazie współdzielonej)."""

    def __init__(self, path: Path | None = None):
        self.path = path or (local_dir() / "config.json")
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        self.data[key] = value
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass


def configured_data_dir(cfg: LocalConfig | None = None) -> Path:
    if os.environ.get("EWIDENCJA_DATA"):
        return Path(os.environ["EWIDENCJA_DATA"])
    cfg = cfg or LocalConfig()
    if cfg.get("data_dir"):
        return Path(cfg.get("data_dir"))
    return local_dir()


def resource_path(rel: str) -> Path:
    """Ścieżka do zasobu (działa również w spakowanym .exe)."""
    base = Path(getattr(sys, "_MEIPASS", exe_dir()))
    return base / rel


def logo_path() -> Path | None:
    """Logo firmy: plik 'logo.png' w folderze danych użytkownika ma pierwszeństwo nad wbudowanym."""
    for p in (local_dir() / "logo.png", resource_path("assets/logo.png")):
        if p.exists():
            return p
    return None

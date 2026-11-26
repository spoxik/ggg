"""Uruchomienie aplikacji (również punkt wejścia dla PyInstaller)."""
import sys

from ewidencja.__main__ import main

if __name__ == "__main__":
    sys.exit(main())

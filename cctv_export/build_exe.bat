@echo off
REM ==============================================================
REM  Budowanie CCTV Export do .exe (Windows, Python 3.10+)
REM  Tworzy:
REM    dist\CCTV-Export-GUI.exe   - wersja z oknem
REM    dist\cctv-export.exe       - wersja konsolowa (CLI)
REM ==============================================================
cd /d "%~dp0"

if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat

python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller

echo.
echo === Buduje wersje z oknem (GUI) ===
pyinstaller --noconfirm --clean --windowed --onefile --name CCTV-Export-GUI cctv_export_gui.py

echo.
echo === Buduje wersje konsolowa (CLI) ===
pyinstaller --noconfirm --clean --console --onefile --name cctv-export cctv_export.py

echo.
echo Gotowe:
echo   dist\CCTV-Export-GUI.exe
echo   dist\cctv-export.exe
echo.
pause

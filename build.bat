@echo off
REM Budowanie EwidencjaTerminow.exe (wymaga Python 3.10+ dla Windows)
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --windowed --onefile --name EwidencjaTerminow --icon assets\icon.ico --add-data "assets\logo.png;assets" run.py
echo.
echo Gotowe: dist\EwidencjaTerminow.exe
pause

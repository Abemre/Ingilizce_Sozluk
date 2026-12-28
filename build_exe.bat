@echo off
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pyinstaller.exe" (
    echo PyInstaller bulunamadi. Kuruluyor...
    "%~dp0.venv\Scripts\python.exe" -m pip install pyinstaller
)
"%~dp0.venv\Scripts\pyinstaller.exe" --noconfirm --clean --noconsole --onedir --name "IngilizceSozluk" main.py
echo.
echo Derleme tamamlandi: dist\IngilizceSozluk\IngilizceSozluk.exe
pause

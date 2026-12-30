@echo off
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pyinstaller.exe" (
    echo PyInstaller bulunamadi. Kuruluyor...
    "%~dp0.venv\Scripts\python.exe" -m pip install pyinstaller
)
if exist "%~dp0dist\IngilizceSozluk\data" (
    xcopy /E /I /Y "%~dp0dist\IngilizceSozluk\data" "%~dp0data_backup_tmp" >nul
)
"%~dp0.venv\Scripts\pyinstaller.exe" --noconfirm --clean --noconsole --onedir --collect-all rapidocr_onnxruntime --hidden-import cv2 --hidden-import numpy --name "IngilizceSozluk" main.py
if exist "%~dp0data_backup_tmp" (
    xcopy /E /I /Y "%~dp0data_backup_tmp" "%~dp0dist\IngilizceSozluk\data" >nul
    rmdir /S /Q "%~dp0data_backup_tmp"
) else if exist "%~dp0data" (
    xcopy /E /I /Y "%~dp0data" "%~dp0dist\IngilizceSozluk\data" >nul
)
echo.
echo Derleme tamamlandi: dist\IngilizceSozluk\IngilizceSozluk.exe
pause

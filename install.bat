@echo off
rem Creates the virtual environment .venv and installs the required packages.
rem Legt die virtuelle Umgebung .venv an und installiert die benoetigten Pakete.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3.12 -m venv .venv || py -3 -m venv .venv
    ) else (
        python -m venv .venv
    )
)
if not exist ".venv\Scripts\python.exe" (
    echo Python not found - please install Python 3.12 from https://www.python.org/downloads/
    echo Python nicht gefunden - bitte Python 3.12 von https://www.python.org/downloads/ installieren
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Done - start with Skadis_Generator.bat / Fertig - Start mit Skadis_Generator.bat
pause

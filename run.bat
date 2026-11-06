@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -m venv .venv
)
.venv\Scripts\python -c "import PySide6, pyqtgraph, numpy, psutil" 2>nul
if errorlevel 1 (
    echo Instaliram pakete...
    .venv\Scripts\python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo Instalacija paketa nije uspjela.
        pause
        exit /b 1
    )
)
.venv\Scripts\python main.py %*
if errorlevel 1 pause

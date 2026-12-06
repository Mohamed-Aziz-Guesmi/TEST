@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv_desktop\Scripts\python.exe"
if not exist "%PY%" set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" main.py
if errorlevel 1 (
    echo.
    echo Echec du lancement de l'application bureau.
    echo Verifiez l'environnement : python -m venv .venv ^&^& .\.venv\Scripts\python.exe -m pip install -r ..\requirements.txt
    pause
)

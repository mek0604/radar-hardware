@echo off
title Radar Hardware BR
cd /d "%~dp0"

set "PY_EXE="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if "%PY_EXE%"=="" (
    where python >nul 2>nul && set "PY_EXE=python"
)

if "%PY_EXE%"=="" (
    echo [ERRO] Python nao encontrado. Instale Python 3.12+ e tente novamente.
    pause
    exit /b 1
)

echo Iniciando Radar Hardware BR em http://127.0.0.1:8765 ...
"%PY_EXE%" app.py --open
pause

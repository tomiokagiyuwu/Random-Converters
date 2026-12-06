@echo off
setlocal

echo ============================================================
echo   UNIVERSAL PDF TOOLKIT - OPTIMIZED DEPENDENCY INSTALLER
echo ============================================================

set "PY_EXE="

if defined VIRTUAL_ENV (
    if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
        set "PY_EXE=%VIRTUAL_ENV%\Scripts\python.exe"
        echo Using active virtual environment: %VIRTUAL_ENV%
    )
)

if not defined PY_EXE (
    if exist "%~dp0.venv\Scripts\python.exe" (
        set "PY_EXE=%~dp0.venv\Scripts\python.exe"
        echo Using project virtual environment: %~dp0.venv
    ) else (
        set "PY_EXE=python"
        echo No local .venv found; using system Python.
    )
)

"%PY_EXE%" --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] Python executable not found: %PY_EXE%
    echo Please install Python 3.10+ or activate your virtual environment.
    pause
    exit /b 1
)

set "INSTALL_MODE="
if /I "%~1"=="--core" set "INSTALL_MODE=1"
if /I "%~1"=="--full" set "INSTALL_MODE=2"

if not defined INSTALL_MODE (
    echo.
    echo Choose installation profile:
    echo   1. Core Optimized Toolkit [Recommended - lightweight, low CPU, all PDF/Office/Table/Printed OCR tools]
    echo   2. Full Suite ^(Core + Handwritten AI OCR with CPU-only PyTorch ^& Transformers^)
    echo.
    set /p INSTALL_MODE="Select (1/2, default 1): "
)
if not defined INSTALL_MODE set "INSTALL_MODE=1"

echo.
echo Upgrading pip...
"%PY_EXE%" -m pip install --upgrade pip
if errorlevel 1 (
    echo [WARNING] pip upgrade failed; continuing with existing pip...
)

echo.
echo Installing optimized core libraries from requirements.txt...
"%PY_EXE%" -m pip install --no-cache-dir -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to install core libraries from requirements.txt.
    echo Check internet connection and Python version, then retry.
    pause
    exit /b 1
)

if "%INSTALL_MODE%"=="2" (
    echo.
    echo Installing CPU-only PyTorch ^(lightweight, avoids 3 GB CUDA download^) and Transformers...
    "%PY_EXE%" -m pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
    if errorlevel 1 (
        echo [WARNING] CPU PyTorch index failed; falling back to default PyPI torch...
        "%PY_EXE%" -m pip install --no-cache-dir torch
        if errorlevel 1 (
            echo [ERROR] Failed to install torch.
            pause
            exit /b 1
        )
    )
    "%PY_EXE%" -m pip install --no-cache-dir transformers
    if errorlevel 1 (
        echo [ERROR] Failed to install transformers.
        pause
        exit /b 1
    )
)

echo.
echo ============================================================
echo   Installation complete! Run: python master.py
echo ============================================================
if "%~1"=="" pause
exit /b 0

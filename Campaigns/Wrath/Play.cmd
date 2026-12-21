@echo off
setlocal
pushd "%~dp0..\.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" App\main.py --wrath
) else if exist "..\..\.venv\Scripts\python.exe" (
    "..\..\.venv\Scripts\python.exe" App\main.py --wrath
) else (
    python App\main.py --wrath
)
if errorlevel 1 pause
popd

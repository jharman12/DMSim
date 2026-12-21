@echo off
setlocal
cd /d "%~dp0"
set "LOCALAPPDATA=%~dp0WarcraftProfile"
if exist "dist-party\DMSim\DMSim.exe" (
    start "" "dist-party\DMSim\DMSim.exe"
    exit /b 0
)
if exist "dist-campaign\DMSim\DMSim.exe" (
    start "" "dist-campaign\DMSim\DMSim.exe"
    exit /b 0
)
if exist "dist-verified\DMSim\DMSim.exe" (
    start "" "dist-verified\DMSim\DMSim.exe"
    exit /b 0
)
if exist "dist\DMSim\DMSim.exe" (
    start "" "dist\DMSim\DMSim.exe"
    exit /b 0
)
echo Build DMSim.spec with PyInstaller before running the packaged launcher.
pause
exit /b 1

@echo off
rem EchoPad for Windows: double-click to install (or to update). See install.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause

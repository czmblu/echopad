@echo off
rem Removes EchoPad (add -Purge to delete your settings too). See uninstall.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1" %*
echo.
pause

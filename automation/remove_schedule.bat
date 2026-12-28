@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -Command "Unregister-ScheduledTask -TaskName YahooFantasyLocal -Confirm"
pause

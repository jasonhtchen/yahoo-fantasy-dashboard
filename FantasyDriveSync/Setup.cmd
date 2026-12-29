@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
 python fantasy_sync.py
) else (
 py -3 fantasy_sync.py
)
if errorlevel 1 pause

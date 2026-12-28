@echo off
setlocal
cd /d "%~dp0"
call "%~dp0run_pipeline.bat" --check-auth

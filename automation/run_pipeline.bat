@echo off
setlocal
cd /d "%~dp0"
set "CONDA_HOME=%USERPROFILE%\anaconda3"
set "PY=%CONDA_HOME%\python.exe"
set "PATH=%CONDA_HOME%;%CONDA_HOME%\Library\bin;%CONDA_HOME%\Scripts;%PATH%"
set "PYTHONUTF8=1"
if not exist "%PY%" (
 echo Missing Anaconda Python. Check CONDA_HOME in run_pipeline.bat
 if /i not "%~1"=="--scheduled" pause
 exit /b 1
)
"%PY%" -c "import pandas; from zoneinfo import ZoneInfo; ZoneInfo('Asia/Taipei'); ZoneInfo('America/Los_Angeles')"
if errorlevel 1 (
 echo Missing dependencies. See README.md
 if /i not "%~1"=="--scheduled" pause
 exit /b 1
)
"%PY%" "%~dp0run_pipeline.py" %*
set "RC=%ERRORLEVEL%"
if /i not "%~1"=="--scheduled" pause
exit /b %RC%

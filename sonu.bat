@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

if exist "%~dp0.venv\Scripts\python.exe" goto run_venv

where py.exe >nul 2>&1
if not errorlevel 1 goto run_launcher

where python.exe >nul 2>&1
if not errorlevel 1 goto run_python

echo FEHLER: Python 3 wurde nicht gefunden. Fuehre zuerst setup.ps1 aus. 1>&2
exit /b 1

:run_venv
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
exit /b %errorlevel%

:run_launcher
py -3 "%~dp0main.py" %*
exit /b %errorlevel%

:run_python
python "%~dp0main.py" %*
exit /b %errorlevel%

@echo off
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

:: Auto-Recovery for .env
if not exist "%~dp0.env" (
    if exist "%~dp0.env.bak" (
        copy "%~dp0.env.bak" "%~dp0.env" >nul
    ) else if exist "%~dp0.env.example" (
        copy "%~dp0.env.example" "%~dp0.env" >nul
    )
)

"C:\Users\user\AppData\Local\Python\pythoncore-3.14-64\python.exe" "%~dp0main.py" --yolo %*

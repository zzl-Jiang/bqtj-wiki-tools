@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

if exist ".venv\Scripts\pythonw.exe" (
    start "爆枪突击 Wiki 工作台" ".venv\Scripts\pythonw.exe" "scripts\studio_gui.py"
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "scripts\studio_gui.py"
    pause
) else (
    start "爆枪突击 Wiki 工作台" pythonw "scripts\studio_gui.py"
)

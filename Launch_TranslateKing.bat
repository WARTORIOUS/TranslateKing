@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "src\translateking.pyw"
) else (
    python "src\translateking.pyw"
)

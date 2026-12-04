@echo off
REM Daily SQLite snapshot. Run from Windows Task Scheduler.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" exit /b 1
".venv\Scripts\python.exe" -m flask --app app backup-db

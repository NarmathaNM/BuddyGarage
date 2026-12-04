@echo off
setlocal
set "TASK_NAME=BuddyGarageDailyBackup"
set "SCRIPT=%~dp0backup_daily.bat"
set "TASK_RUN=cmd.exe /c ""%SCRIPT%"""
schtasks /Create /SC DAILY /ST 02:00 /TN "%TASK_NAME%" /TR "%TASK_RUN%" /F
if errorlevel 1 (
  echo Could not create the scheduled task. Try running this file as Administrator.
  pause
  exit /b 1
)
echo Daily database backup scheduled for 2:00 AM.
echo Backups are stored in the instance\backups folder unless BACKUP_DIR is configured.
pause

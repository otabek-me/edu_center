@echo off
set DIR=D:\Projects\copilot-edu
"%DIR%\.venv\Scripts\python.exe" manage.py seed_demo --dataset it_center --seed --settings=config.settings.seeddev
echo.
echo Press any key to continue...
pause >nul
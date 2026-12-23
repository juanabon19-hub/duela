@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 core\publicar.py instalar
set "rc=%errorlevel%"
pause
exit /b %rc%

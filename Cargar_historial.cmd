@echo off
cd /d "%~dp0"
echo Carga historica local. Consultara NBA Stats y las actas del CDN.
echo Puedes cerrar esta ventana. La tarea retomara los pendientes por lotes.
".venv\Scripts\python.exe" -X utf8 -m sports.nba.pipeline
pause

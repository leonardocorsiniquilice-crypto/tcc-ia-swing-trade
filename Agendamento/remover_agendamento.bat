@echo off
echo Removendo o agendamento unico das 3 fases...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0remover_agendamento.ps1"
echo.
pause

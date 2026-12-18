@echo off
echo Removendo as tarefas automaticas da Fase 1...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0remover_agendamento.ps1"
echo.
pause

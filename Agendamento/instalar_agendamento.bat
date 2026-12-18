@echo off
echo Criando o agendamento unico das 3 fases (e removendo as tarefas antigas)...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_agendamento.ps1"
echo.
pause

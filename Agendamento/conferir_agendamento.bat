@echo off
echo Conferindo o agendamento do TCC...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0conferir_agendamento.ps1"
echo.
pause

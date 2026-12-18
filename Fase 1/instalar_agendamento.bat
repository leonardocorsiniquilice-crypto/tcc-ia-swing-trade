@echo off
echo Agendamento automatico do TCC:
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_agendamento.ps1"
echo.
pause

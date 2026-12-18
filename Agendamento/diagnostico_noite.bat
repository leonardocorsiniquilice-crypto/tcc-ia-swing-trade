@echo off
cd /d "%~dp0"
echo Diagnostico da tarefa da noite do TCC (so le registros do Windows; nao muda nada)...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0diagnostico_noite.ps1"
echo.
echo Pode fechar esta janela e avisar o Claude.
pause

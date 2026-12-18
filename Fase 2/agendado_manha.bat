@echo off
rem Usado pelo Agendador de Tarefas do Windows (sem janela de pausa).
rem A saida vai para logs\manha.txt (cada rodada acrescenta no fim).
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "logs" mkdir "logs"
set "PY="
if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo ================================================================ >> "logs\manha.txt"
"%PY%" executar_fase2.py --manha --enviar >> "logs\manha.txt" 2>&1
set "CODIGO=%ERRORLEVEL%"
echo (codigo de saida: %CODIGO%) >> "logs\manha.txt"
endlocal & exit /b %CODIGO%
:semvenv
echo %DATE% %TIME% ERRO: venv do Python nao encontrado >> "logs\manha.txt"
endlocal & exit /b 2

@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo Fase 3 - agentes, camada academica e Alpaca (para enviar ordens: rodar_fase3.bat --enviar)
echo.
"%PY%" executar_fase3.py %*
goto fim
:semvenv
echo Nao encontrei o ambiente virtual (venv) do Python.
echo Procurei em: %~dp0venv e em %USERPROFILE%\venv
echo Ligue o seu venv no CMD e rode o programa por la (veja o LEIA_ME.txt).
:fim
echo.
pause
endlocal

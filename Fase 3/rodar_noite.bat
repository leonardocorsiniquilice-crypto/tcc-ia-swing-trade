@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo Fase 3 - ETAPA DA NOITE (analisa as 7 acoes; nao envia ordens)
echo.
"%PY%" executar_fase3.py --noite %*
goto fim
:semvenv
echo Nao encontrei o ambiente virtual (venv) do Python.
echo Procurei em: %~dp0venv e em %USERPROFILE%\venv
echo Ligue o seu venv no CMD e rode o programa por la (veja o LEIA_ME.txt).
:fim
echo.
pause
endlocal

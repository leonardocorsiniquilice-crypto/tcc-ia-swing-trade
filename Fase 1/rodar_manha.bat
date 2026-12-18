@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%~dp0venv\Scripts\python.exe" set "PY=%~dp0venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo Fase 1 - ETAPA DA MANHA (checagem de preco + ENVIO das ordens na conta PAPER)
echo.
"%PY%" executar_fase1.py --manha --enviar %*
goto fim
:semvenv
echo Nao encontrei o ambiente virtual (venv) do Python.
echo Procurei em: %~dp0venv e em %USERPROFILE%\venv
echo Ligue o seu venv no CMD e rode o programa por la (veja o LEIA_ME.txt).
:fim
echo.
pause
endlocal

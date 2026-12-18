@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo REVISAO SEMANAL DO TCC (autoavaliacao dos agentes + relatorio HTML)
echo Sem opcoes: revisao OFICIAL (grava as licoes).  Com --ensaio: so o relatorio.
echo.
"%PY%" revisao_semanal.py %*
echo.
echo Relatorio na pasta  TCC\Relatorios  (abra o .html no navegador).
goto fim
:semvenv
echo Nao encontrei o ambiente virtual (venv) do Python em %USERPROFILE%\venv
:fim
echo.
pause
endlocal

@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY="
if exist "%USERPROFILE%\venv\Scripts\python.exe" set "PY=%USERPROFILE%\venv\Scripts\python.exe"
if not defined PY if exist "%~dp0..\Fase 1\venv\Scripts\python.exe" set "PY=%~dp0..\Fase 1\venv\Scripts\python.exe"
if not defined PY goto semvenv
echo ====================================================================
echo  TCC - COLETA FINAL  (SO LEITURA: nenhuma ordem e enviada)
echo ====================================================================
echo  Passo 1: le as contas da Alpaca das 3 fases e calcula o
echo           "encerramento hoje" (as posicoes continuam abertas).
echo  Passo 2: refaz as revisoes semanais em ENSAIO: 9 chamadas ao
echo           Gemini, nenhuma licao e gravada.
echo  Leva alguns minutos. Nao feche esta janela.
echo.
"%PY%" "%~dp0coleta_final.py" %*
echo.
echo Resumo em  Coleta_final\saida\ultima\RESUMO.txt
pause
endlocal
exit /b
:semvenv
echo Nao encontrei o Python do venv em %USERPROFILE%\venv
pause
endlocal
exit /b 2

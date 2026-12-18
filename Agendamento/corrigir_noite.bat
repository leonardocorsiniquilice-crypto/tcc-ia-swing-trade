@echo off
cd /d "%~dp0"
echo CORRECAO DA ROTINA DA NOITE DO TCC
echo  1) diagnostico  2) teste pelo Agendador (nenhuma fase, nenhuma ordem)
echo  3) reinstala as tarefas sem janela  4) dispara a noite de hoje, se ainda da tempo
echo Leva uns 3 minutos. NAO clique dentro desta janela enquanto roda
echo (um clique numa janela preta PAUSA o programa; se clicar sem querer, aperte Esc).
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0corrigir_noite.ps1"
echo.
echo Pronto. Resultado em Agendamento\logs\diagnostico_29-10.txt
echo Pode fechar esta janela e avisar o Claude.
pause

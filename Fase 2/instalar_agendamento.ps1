# (28 out. 2026) O agendamento agora e UNICO para as 3 fases.
# Este arquivo nao cria mais tarefas: use Desktop\TCC\Agendamento\instalar_agendamento.bat
Write-Host 'O agendamento por fase foi substituido pelo AGENDAMENTO UNICO das 3 fases.'
Write-Host ''
Write-Host 'Use, com dois cliques:'
Write-Host ('   ' + (Join-Path (Split-Path -Parent $PSScriptRoot) 'Agendamento\instalar_agendamento.bat'))
Write-Host ''
Write-Host 'Ele roda Fase 1 -> Fase 2 -> Fase 3 em sequencia, a noite e de manha, e remove as'
Write-Host 'tarefas antigas (por fase). Detalhes: Agendamento\LEIA_ME.txt'

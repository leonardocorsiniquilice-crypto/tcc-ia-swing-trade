# TCC - AGENDAMENTO UNICO: cria as tarefas que rodam as 3 fases em sequencia e REMOVE as 6
# tarefas antigas (uma noite e uma manha por fase). Pode rodar de novo: substitui.
#   - Noite (21:05 desde 03/11/2026; antes 18:00), Manha (07:40): de segunda a sexta
#   - Noite REPESCAGEM (23:30 desde 03/11/2026; antes 20:30): roda a noite so se ela nao terminou
#   - Revisao semanal (sabado 10:00, desde 29/10/2026): autoavaliacao dos agentes, licoes e
#     relatorio HTML (pasta Semanal)
#   - LANCADOR SEM JANELA (desde a noite de 29/10/2026): as tarefas chamam
#     pythonw.exe iniciar_etapa.pyw <etapa>  (sem console) em vez do powershell.exe direto.
#     Nas noites de 28 e 29/10 a tarefa das 18h ficou "em execucao" sem o script escrever
#     nada; o lancador cria o PowerShell sem janela, com -NonInteractive, e anota cada
#     disparo em logs\disparos.txt. Sem o Python do venv, volta ao powershell.exe direto.
$ErrorActionPreference = 'Stop'
$pasta = $PSScriptRoot
$script = Join-Path $pasta 'rodar_fases.ps1'
$dias = 'Monday','Tuesday','Wednesday','Thursday','Friday'
# a noite (e a repescagem) tambem roda aos domingos: rodada de domingo (desde 01/11/2026)
$diasNoite = @('Sunday') + $dias
$lancador = Join-Path $pasta 'iniciar_etapa.pyw'
$pythonw = Join-Path $env:USERPROFILE 'venv\Scripts\pythonw.exe'
$usarLancador = (Test-Path $lancador) -and (Test-Path $pythonw)

# PowerShell do agendamento que ficou parado ANTES de comecar (sem trava com o seu numero e
# aberto ha mais de 10 min) e encerrado: ele nunca roda nada e so ocupa a tarefa.
function Encerrar-Travados {
  $agora = Get-Date
  try {
    $procs = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction Stop |
               Where-Object { $_.CommandLine -like '*rodar_fases.ps1*' -and
                              $_.CommandLine -notlike '*-Simular*' -and $_.CommandLine -notlike '*-Teste*' })
  } catch { return }
  foreach ($p in $procs) {
    $etapa = if ($p.CommandLine -like '*-Etapa manha*') { 'manha' } else { 'noite' }
    $trava = Join-Path $pasta ("logs\{0}.trava" -f $etapa)
    $dono = ''
    if (Test-Path $trava) { $dono = ((Get-Content -Path $trava -TotalCount 1) -split ' ')[0] }
    $minutos = ($agora - $p.CreationDate).TotalMinutes
    if ($dono -ne "$($p.ProcessId)" -and $minutos -gt 10) {
      try {
        & taskkill.exe /PID $p.ProcessId /T /F | Out-Null
        Write-Host ("Encerrado um PowerShell do agendamento parado havia {0:N0} min (processo {1}, etapa {2})." -f $minutos, $p.ProcessId, $etapa)
      } catch { }
    }
  }
}
Encerrar-Travados

$antigas = @(
  'TCC Fase 1 - Noite (analise)',
  'TCC Fase 1 - Manha (checagem e ordens)',
  'TCC Fase 2 - Noite (analise)',
  'TCC Fase 2 - Manha (checagem e ordens)',
  'TCC Fase 3 - Noite (analise)',
  'TCC Fase 3 - Manha (checagem e ordens)',
  'TCC - Todas as fases - Noite (repescagem 20h30)'    # virou a repescagem das 23h30 (03/11/2026)
)
foreach ($n in $antigas) {
  try { Unregister-ScheduledTask -TaskName $n -TaskPath '\TCC\' -Confirm:$false -ErrorAction Stop
        Write-Host "Removida a tarefa antiga: $n" }
  catch { }
}

# O rodar_fases.ps1 calcula o horario certo, que muda com o horario de verao dos EUA:
#   manha: dispara 07:40 -> espera e comeca 2h45 antes da abertura (07:45 ou 08:45)
#   noite: dispara 21:05 -> comeca 3h05 depois do fechamento (21:05; no horario de verao dos
#          EUA o inicio calculado e 20:05, ja passou, e a noite comeca na hora)
$tarefas = @(
  @{ Nome = 'TCC - Todas as fases - Noite (analises)'; Etapa = 'noite'; Hora = '21:05'; Extra = ''; Dias = $diasNoite },
  @{ Nome = 'TCC - Todas as fases - Noite (repescagem 23h30)'; Etapa = 'noite'; Hora = '23:30'; Extra = ' -Repescagem'; Dias = $diasNoite },
  @{ Nome = 'TCC - Todas as fases - Manha (checagens e ordens)'; Etapa = 'manha'; Hora = '07:40'; Extra = ''; Dias = $dias }
)
$config = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Hours 5) -MultipleInstances IgnoreNew

foreach ($t in $tarefas) {
  if ($usarLancador) {
    $opcao = if ($t.Extra -like '*Repescagem*') { ' --repescagem' } else { '' }
    $argumentos = '"{0}" {1}{2}' -f $lancador, $t.Etapa, $opcao
    $acao = New-ScheduledTaskAction -Execute $pythonw -Argument $argumentos -WorkingDirectory $pasta
  } else {
    $argumentos = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Etapa {1} -SemConsole{2}' -f $script, $t.Etapa, $t.Extra
    $acao = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argumentos -WorkingDirectory $pasta
  }
  $gatilho = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $t.Dias -At $t.Hora
  Register-ScheduledTask -TaskName $t.Nome -TaskPath '\TCC\' -Action $acao -Trigger $gatilho `
    -Settings $config -Description 'TCC - roda Fase 1, Fase 2 e Fase 3 em sequencia' -Force | Out-Null
  $quando = if ($t.Dias -contains 'Sunday') { 'de domingo a sexta' } else { 'de segunda a sexta' }
  Write-Host ("OK: '{0}' {1} (dispara as {2})" -f $t.Nome, $quando, $t.Hora)
}

# Revisao semanal: sabado 10:00, direto no Python do ambiente virtual (pythonw = sem janela).
$pastaSemanal = Join-Path (Split-Path -Parent $pasta) 'Semanal'
$revisao = Join-Path $pastaSemanal 'revisao_semanal.py'
$python = Join-Path $env:USERPROFILE 'venv\Scripts\pythonw.exe'
if (-not (Test-Path $python)) { $python = Join-Path $env:USERPROFILE 'venv\Scripts\python.exe' }
if ((Test-Path $revisao) -and (Test-Path $python)) {
  $configSemanal = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew
  $acao = New-ScheduledTaskAction -Execute $python -Argument ('"{0}"' -f $revisao) -WorkingDirectory $pastaSemanal
  $gatilho = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Saturday -At '10:00'
  Register-ScheduledTask -TaskName 'TCC - Revisao semanal (sabado)' -TaskPath '\TCC\' -Action $acao `
    -Trigger $gatilho -Settings $configSemanal -Description 'TCC - autoavaliacao semanal dos agentes e relatorio' `
    -Force | Out-Null
  Write-Host "OK: 'TCC - Revisao semanal (sabado)' aos sabados (dispara as 10:00)"
} else {
  Write-Host "AVISO: nao encontrei $revisao ou o Python do venv ($python): revisao semanal NAO agendada."
}

Write-Host ''
if ($usarLancador) {
  Write-Host ("Lancador: SEM JANELA (pythonw.exe iniciar_etapa.pyw). Cada disparo fica em {0}" -f (Join-Path $pasta 'logs\disparos.txt'))
} else {
  Write-Host ("AVISO: nao encontrei {0} ou {1}: as tarefas usam o powershell.exe direto (como antes)." -f $pythonw, $lancador)
}
Write-Host ''
Write-Host 'Pronto. Horarios de hoje:'
& $script -Etapa manha -Simular
& $script -Etapa noite -Simular

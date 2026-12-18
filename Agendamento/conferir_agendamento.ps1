# TCC - mostra as tarefas do TCC no Agendador do Windows e os horarios calculados de hoje.
$script = Join-Path $PSScriptRoot 'rodar_fases.ps1'
Write-Host 'Tarefas na pasta TCC do Agendador de Tarefas:'
$tarefas = @(Get-ScheduledTask -TaskPath '\TCC\' -ErrorAction SilentlyContinue)
if ($tarefas.Count -eq 0) { Write-Host '  (nenhuma) -> rode instalar_agendamento.bat' }
foreach ($t in $tarefas) {
  $i = $t | Get-ScheduledTaskInfo
  $ultima = if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { '{0:dd/MM HH:mm} (resultado {1})' -f $i.LastRunTime, $i.LastTaskResult } else { 'nunca rodou' }
  Write-Host ('  {0}' -f $t.TaskName)
  Write-Host ('      estado: {0} | proxima: {1:dd/MM HH:mm} | ultima: {2}' -f $t.State, $i.NextRunTime, $ultima)
  if ($t.TaskName -like 'TCC Fase *') {
    Write-Host '      ATENCAO: tarefa ANTIGA (por fase). Rode instalar_agendamento.bat para remove-la.'
  }
}
$disparos = Join-Path $PSScriptRoot 'logs\disparos.txt'
if (Test-Path $disparos) {
  Write-Host ''
  Write-Host 'Ultimos disparos (logs\disparos.txt):'
  Get-Content -Path $disparos -Encoding UTF8 -Tail 8 | ForEach-Object { Write-Host ('  ' + $_) }
}
Write-Host ''
& $script -Etapa manha -Simular
Write-Host ''
& $script -Etapa noite -Simular

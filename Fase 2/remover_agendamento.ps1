# FASE 2 - remove as duas tarefas do Agendador de Tarefas do Windows.
$nomes = 'TCC Fase 2 - Noite (analise)','TCC Fase 2 - Manha (checagem e ordens)'
foreach ($n in $nomes) {
  try { Unregister-ScheduledTask -TaskName $n -TaskPath '\TCC\' -Confirm:$false -ErrorAction Stop
        Write-Host "Removida: $n" }
  catch { Write-Host "Nao existia: $n" }
}

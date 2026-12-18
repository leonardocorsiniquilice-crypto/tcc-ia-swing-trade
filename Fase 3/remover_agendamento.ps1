# FASE 3 - remove as duas tarefas da Fase 3 (as da Fase 2 continuam).
$nomes = 'TCC Fase 3 - Noite (analise)','TCC Fase 3 - Manha (checagem e ordens)'
foreach ($n in $nomes) {
  try { Unregister-ScheduledTask -TaskName $n -TaskPath '\TCC\' -Confirm:$false -ErrorAction Stop
        Write-Host "Removida: $n" }
  catch { Write-Host "Nao existia: $n" }
}

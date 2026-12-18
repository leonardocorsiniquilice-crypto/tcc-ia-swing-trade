# TCC - remove as 2 tarefas do AGENDAMENTO UNICO (nao mexe em mais nada).
$nomes = 'TCC - Todas as fases - Noite (analises)','TCC - Todas as fases - Manha (checagens e ordens)'
foreach ($n in $nomes) {
  try { Unregister-ScheduledTask -TaskName $n -TaskPath '\TCC\' -Confirm:$false -ErrorAction Stop
        Write-Host "Removida: $n" }
  catch { Write-Host "Nao existia: $n" }
}

# TCC - CORRECAO DA ROTINA DA NOITE (29/10/2026). Rode com  corrigir_noite.bat  (dois cliques).
#
# Nas noites de 28 e 29/10 a tarefa das 18h ficou "em execucao" sem o rodar_fases.ps1 escrever
# uma unica linha (de manha, com o mesmo script, funcionou). Este arquivo, em ordem:
#   1. DIAGNOSTICO: tarefas do TCC, processos parados, registros do Windows desde as 17h30,
#      configuracoes que podem travar um PowerShell escondido -> logs\diagnostico_29-10.txt
#   2. TESTE A/B pelo proprio Agendador (tarefas temporarias, apagadas no fim; NENHUMA fase
#      roda, nenhuma ordem): A = jeito antigo (powershell.exe direto, janela escondida);
#      B = lancador novo sem janela (pythonw.exe iniciar_etapa.pyw).
#   3. Encerra o PowerShell do agendamento que ficou parado e reinstala as tarefas com o
#      lancador novo (instalar_agendamento.ps1).
#   4. Se ainda da tempo (ate 23h30 de Nova York = 00h30 de Brasilia ate 31/10), dispara a
#      noite de HOJE pela tarefa de repescagem (que agora usa o lancador novo).
$ErrorActionPreference = 'Continue'
$pasta = $PSScriptRoot
$pastaLogs = Join-Path $pasta 'logs'
if (-not (Test-Path $pastaLogs)) { New-Item -ItemType Directory -Path $pastaLogs | Out-Null }
$saida = Join-Path $pastaLogs 'diagnostico_29-10.txt'
$inicioJanela = (Get-Date).Date.AddHours(17).AddMinutes(30)
if ((Get-Date).Hour -lt 12) { $inicioJanela = $inicioJanela.AddDays(-1) }
$linhas = New-Object System.Collections.Generic.List[string]
function L([string]$t) { $linhas.Add($t); Write-Host $t }
function Gravar { try { Set-Content -Path $saida -Value $linhas -Encoding UTF8 } catch { } }
function Curto($m, [int]$n = 400) {
  if ($null -eq $m) { return '' }
  $s = ("$m" -replace '\s+', ' ').Trim()
  if ($s.Length -gt $n) { $s = $s.Substring(0, $n) + '...' }
  return $s
}
function Significado([int64]$c) {
  switch ($c) {
    0 { 'terminou bem' } 1 { 'terminou com falha em alguma acao (codigo 1)' }
    2 { 'nao comecou (codigo 2)' } 3 { 'erro inesperado (codigo 3)' }
    267008 { 'pronta' } 267009 { 'EM EXECUCAO agora' } 267011 { 'ainda nao rodou' }
    267014 { 'INTERROMPIDA pelo usuario' } 2147750687 { 'ja estava rodando (instancia nova ignorada)' }
    default { 'outro' }
  }
}
function Eventos([hashtable]$filtro, [string]$titulo, [scriptblock]$onde = $null, [int]$max = 40) {
  L ''
  L "=== $titulo ==="
  try {
    $ev = @(Get-WinEvent -FilterHashtable $filtro -ErrorAction Stop)
    if ($onde) { $ev = @($ev | Where-Object $onde) }
    if ($ev.Count -eq 0) { L '  (nenhum evento)'; return }
    foreach ($e in ($ev | Sort-Object TimeCreated | Select-Object -Last $max)) {
      L ('  {0:dd/MM HH:mm:ss} | {1} | id {2} | {3}' -f $e.TimeCreated, $e.ProviderName, $e.Id, (Curto $e.Message 350))
    }
  } catch { L ('  (sem eventos ou sem acesso: {0})' -f (Curto $_.Exception.Message 200)) }
}
function Tarefas-TCC {
  try {
    foreach ($t in @(Get-ScheduledTask -TaskPath '\TCC\' -ErrorAction Stop)) {
      $i = $t | Get-ScheduledTaskInfo
      L ('  {0}' -f $t.TaskName)
      L ('    estado {0} | ultima {1:dd/MM HH:mm:ss} -> {2} (0x{3:X}: {4}) | proxima {5:dd/MM HH:mm} | perdidas {6}' -f `
         $t.State, $i.LastRunTime, $i.LastTaskResult, $i.LastTaskResult, (Significado $i.LastTaskResult), $i.NextRunTime, $i.NumberOfMissedRuns)
      foreach ($a in $t.Actions) { L ('    acao: {0} {1}' -f $a.Execute, $a.Arguments) }
      L ('    usuario {0} | logon {1} | nivel {2}' -f $t.Principal.UserId, $t.Principal.LogonType, $t.Principal.RunLevel)
    }
  } catch { L ('  (nao consegui ler as tarefas: {0})' -f (Curto $_.Exception.Message)) }
}
function Processos-Relevantes {
  try {
    $nomes = 'powershell.exe', 'pwsh.exe', 'pythonw.exe', 'python.exe', 'cmd.exe', 'conhost.exe', 'wscript.exe', 'WindowsTerminal.exe', 'OpenConsole.exe'
    $procs = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $nomes -contains $_.Name })
    $doTCC = @($procs | Where-Object { $_.CommandLine -match 'rodar_fases|iniciar_etapa|executar_fase|agendado_|revisao_semanal' })
    L ('  {0} processo(s) do TCC agora:' -f $doTCC.Count)
    foreach ($p in $doTCC) {
      L ('  - {0} {1} | pai {2} | aberto {3:dd/MM HH:mm:ss} | {4}' -f $p.Name, $p.ProcessId, $p.ParentProcessId, $p.CreationDate, (Curto $p.CommandLine 260))
      try {
        $g = Get-Process -Id $p.ProcessId -ErrorAction Stop
        $estados = ($g.Threads | Group-Object { "$($_.ThreadState)/$($_.WaitReason)" } | ForEach-Object { "{0} x{1}" -f $_.Name, $_.Count }) -join ', '
        L ('      threads: {0} | CPU {1:N1} s | janela: "{2}" visivel={3}' -f $estados, $g.CPU, $g.MainWindowTitle, ($g.MainWindowHandle -ne 0))
      } catch { }
      $filhos = @($procs | Where-Object { $_.ParentProcessId -eq $p.ProcessId })
      foreach ($f in $filhos) { L ('      filho: {0} {1} | {2}' -f $f.Name, $f.ProcessId, (Curto $f.CommandLine 160)) }
    }
  } catch { L ('  (nao consegui listar processos: {0})' -f (Curto $_.Exception.Message)) }
}

L ('CORRECAO DA NOITE - diagnostico gerado em {0:dd/MM/yyyy HH:mm:ss} | eventos desde {1:dd/MM HH:mm}' -f (Get-Date), $inicioJanela)
L ('Computador: {0} | Windows: {1} | PowerShell {2}' -f $env:COMPUTERNAME, [System.Environment]::OSVersion.VersionString, $PSVersionTable.PSVersion)
try { L ('Ultima inicializacao do Windows: {0:dd/MM/yyyy HH:mm:ss}' -f (Get-CimInstance Win32_OperatingSystem).LastBootUpTime) } catch { }
L ('Tela bloqueada agora: {0}' -f [bool](Get-Process LogonUI -ErrorAction SilentlyContinue))

L ''
L '=== 1. Tarefas do TCC ANTES da correcao ==='
Tarefas-TCC
L ''
L '=== 2. Processos do TCC rodando agora (antes da correcao) ==='
Processos-Relevantes
L ''
L '=== 3. Arquivos em Agendamento\logs ==='
foreach ($f in @(Get-ChildItem -Path $pastaLogs -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime)) {
  L ('  {0} ({1:dd/MM HH:mm}, {2} bytes)' -f $f.Name, $f.LastWriteTime, $f.Length)
}

Eventos @{ LogName = 'Windows PowerShell'; StartTime = $inicioJanela; Id = 400, 403 } `
  '4. PowerShell que INICIARAM/terminaram (400/403) com rodar_fases ou iniciar_etapa' `
  { $_.Message -match 'rodar_fases|iniciar_etapa' }
try {
  $logTS = Get-WinEvent -ListLog 'Microsoft-Windows-TaskScheduler/Operational' -ErrorAction Stop
  L ''
  L ('Historico do Agendador de Tarefas ligado: {0}' -f $logTS.IsEnabled)
} catch { }
Eventos @{ LogName = 'Microsoft-Windows-TaskScheduler/Operational'; StartTime = $inicioJanela } `
  '5. Agendador de Tarefas (eventos das tarefas do TCC)' { $_.Message -like '*\TCC\*' } 60
Eventos @{ LogName = 'Microsoft-Windows-Windows Defender/Operational'; StartTime = $inicioJanela } `
  '6. Antivirus (Defender): deteccoes e bloqueios' { $_.Id -in 1006, 1007, 1015, 1116, 1117, 1121, 1122, 1123, 1124, 1125, 1126, 5007 }
Eventos @{ LogName = 'Application'; StartTime = $inicioJanela; Level = 1, 2 } '7. Aplicativos: erros' $null 25
Eventos @{ LogName = 'System'; StartTime = $inicioJanela } '8. Sistema: energia, suspensao, desligamento' `
  { ($_.ProviderName -match 'Kernel-Power|Power-Troubleshooter') -or ($_.Id -in 41, 42, 107, 506, 507, 1074, 6006, 6008) }

L ''
L '=== 9. Configuracoes que podem travar um PowerShell escondido ==='
try { foreach ($e in (Get-ExecutionPolicy -List)) { L ('  politica de execucao {0}: {1}' -f $e.Scope, $e.ExecutionPolicy) } } catch { }
try {
  $mp = Get-MpPreference -ErrorAction Stop
  L ('  Defender: acesso controlado a pastas={0} | regras ASR: {1}' -f $mp.EnableControlledFolderAccess, (@($mp.AttackSurfaceReductionRules_Ids).Count))
} catch { L '  Defender: (nao consegui ler)' }
try {
  foreach ($av in @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction Stop)) {
    L ('  antivirus instalado: {0} (estado {1})' -f $av.displayName, $av.productState)
  }
} catch { }
try {
  $c = Get-ItemProperty -Path 'HKCU:\Console' -ErrorAction Stop
  L ('  console: QuickEdit={0} (1 = um clique na janela PAUSA o programa)' -f $c.QuickEdit)
  $d = Get-ItemProperty -Path 'HKCU:\Console\%%Startup' -ErrorAction SilentlyContinue
  if ($d) { L ('  terminal padrao: console={0} terminal={1}' -f $d.DelegationConsole, $d.DelegationTerminal) }
} catch { }
foreach ($arq in 'rodar_fases.ps1', 'iniciar_etapa.pyw') {
  $z = Get-Item -Path (Join-Path $pasta $arq) -Stream Zone.Identifier -ErrorAction SilentlyContinue
  L ('  {0}: marca de "baixado da internet"={1}' -f $arq, [bool]$z)
}
$pythonw = Join-Path $env:USERPROFILE 'venv\Scripts\pythonw.exe'
L ('  pythonw do venv: {0} ({1})' -f $pythonw, (Test-Path $pythonw))
Gravar

# ------------------------------------------------------------------ teste A/B pelo Agendador
function Testar-Pelo-Agendador([string]$rotulo, [string]$executavel, [string]$argumentos) {
  $nome = "TCC - TESTE $rotulo (apagar)"
  $teste = Join-Path $pastaLogs 'teste.txt'
  Remove-Item -Path $teste -ErrorAction SilentlyContinue
  $resultado = 'FALHOU'
  try {
    $acao = New-ScheduledTaskAction -Execute $executavel -Argument $argumentos -WorkingDirectory $pasta
    $gatilho = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddYears(1))
    $config = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $nome -TaskPath '\TCC\' -Action $acao -Trigger $gatilho -Settings $config -Force -ErrorAction Stop | Out-Null
    $t0 = Get-Date
    Start-ScheduledTask -TaskName $nome -TaskPath '\TCC\' -ErrorAction Stop
    $ok = $false
    while (((Get-Date) - $t0).TotalSeconds -lt 75) {
      Start-Sleep -Seconds 3
      if ((Test-Path $teste) -and ((Get-Content -Path $teste -Raw -ErrorAction SilentlyContinue) -match 'TESTE OK')) { $ok = $true; break }
    }
    $seg = ((Get-Date) - $t0).TotalSeconds
    Start-Sleep -Seconds 3
    $info = Get-ScheduledTaskInfo -TaskName $nome -TaskPath '\TCC\'
    $estado = (Get-ScheduledTask -TaskName $nome -TaskPath '\TCC\').State
    if ($ok) {
      $resultado = 'OK'
      L ('  TESTE {0}: OK em {1:N0} s | tarefa {2}, ultimo resultado 0x{3:X}' -f $rotulo, $seg, $estado, $info.LastTaskResult)
      L ('      {0}' -f (Curto ((Get-Content -Path $teste -ErrorAction SilentlyContinue) -join ' / ') 300))
    } else {
      L ('  TESTE {0}: FALHOU - em {1:N0} s o script NAO escreveu nada | tarefa {2}, resultado 0x{3:X}' -f $rotulo, $seg, $estado, $info.LastTaskResult)
      L '      processos do teste enquanto parado:'
      Processos-Relevantes
    }
  } catch {
    L ('  TESTE {0}: ERRO ao montar o teste: {1}' -f $rotulo, (Curto $_.Exception.Message 250))
  } finally {
    try { Stop-ScheduledTask -TaskName $nome -TaskPath '\TCC\' -ErrorAction SilentlyContinue } catch { }
    try {
      Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*-Teste*' -or $_.CommandLine -like '*--teste*' } |
        ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F | Out-Null }
    } catch { }
    try { Unregister-ScheduledTask -TaskName $nome -TaskPath '\TCC\' -Confirm:$false -ErrorAction SilentlyContinue } catch { }
  }
  return $resultado
}

L ''
L '=== 10. TESTE A/B pelo Agendador (nenhuma fase roda, nenhuma ordem) ==='
$script = Join-Path $pasta 'rodar_fases.ps1'
$lancador = Join-Path $pasta 'iniciar_etapa.pyw'
$a = Testar-Pelo-Agendador 'A' 'powershell.exe' ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{0}" -Etapa noite -Teste' -f $script)
Gravar
$b = 'SEM_PYTHONW'
if (Test-Path $pythonw) { $b = Testar-Pelo-Agendador 'B' $pythonw ('"{0}" noite --teste' -f $lancador) }
else { L '  TESTE B: pulado (nao encontrei o pythonw.exe do venv)' }
Gravar

# ------------------------------------------------------------------ reinstalar
L ''
L '=== 11. Encerrando tarefas presas e reinstalando (lancador sem janela) ==='
foreach ($etapa in 'noite', 'manha') {
  $trava = Join-Path $pastaLogs ("{0}.trava" -f $etapa)
  $vivo = $false
  if (Test-Path $trava) {
    $num = ((Get-Content -Path $trava -TotalCount 1) -split ' ')[0]
    $vivo = [bool](Get-Process -Id ([int]$num) -ErrorAction SilentlyContinue)
  }
  if ($vivo) { L ("  {0}: uma execucao de verdade esta rodando (trava ativa); nao mexi." -f $etapa); continue }
  foreach ($t in @(Get-ScheduledTask -TaskPath '\TCC\' -ErrorAction SilentlyContinue | Where-Object { $_.State -eq 'Running' })) {
    $ehDaEtapa = ($etapa -eq 'noite' -and $t.TaskName -like '*Noite*') -or ($etapa -eq 'manha' -and $t.TaskName -like '*Manha*')
    if ($ehDaEtapa) {
      try { Stop-ScheduledTask -TaskName $t.TaskName -TaskPath '\TCC\' -ErrorAction Stop; L ("  Tarefa presa encerrada: {0}" -f $t.TaskName) }
      catch { L ("  Nao consegui encerrar {0}: {1}" -f $t.TaskName, (Curto $_.Exception.Message 150)) }
    }
  }
}
try {
  $saidaInst = & (Join-Path $pasta 'instalar_agendamento.ps1') *>&1 | Out-String
  foreach ($l in ($saidaInst -split "`r?`n")) { if ($l.Trim()) { L ('  ' + $l.Trim()) } }
} catch { L ('  ERRO ao reinstalar: {0}' -f (Curto $_.Exception.Message 300)) }
L ''
L '=== 12. Tarefas do TCC DEPOIS da correcao ==='
Tarefas-TCC
Gravar

# ------------------------------------------------------------------ noite de hoje
L ''
L '=== 13. Noite de HOJE ==='
$tzNY = [System.TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
$agoraNY = [System.TimeZoneInfo]::ConvertTime((Get-Date), $tzNY)
$logNoite = Join-Path $pastaLogs 'noite.txt'
$hoje = '{0:dd/MM/yyyy}' -f (Get-Date)
$jaTerminou = (Test-Path $logNoite) -and (@(Get-Content $logNoite -Encoding UTF8 | Where-Object { $_.StartsWith($hoje) -and $_.Contains('Resumo:') }).Count -gt 0)
$dentroDoHorario = ($agoraNY.Hour -ge 16) -and (($agoraNY.Hour -lt 23) -or ($agoraNY.Hour -eq 23 -and $agoraNY.Minute -lt 30))
if ($jaTerminou) {
  L '  A noite de hoje ja terminou (ha "Resumo:" de hoje em logs\noite.txt). Nada a fazer.'
} elseif (-not $dentroDoHorario) {
  L ('  Fora do horario da noite (Nova York agora: {0:HH:mm}). A manha vai analisar as acoes que faltarem.' -f $agoraNY)
} elseif ($b -eq 'OK' -or $a -eq 'OK') {
  $tarefa = 'TCC - Todas as fases - Noite (repescagem 23h30)'   # antes de 03/11/2026: 20h30
  try {
    Start-ScheduledTask -TaskName $tarefa -TaskPath '\TCC\' -ErrorAction Stop
    L ("  Disparei a tarefa '{0}' agora (lancador {1})." -f $tarefa, $(if ($b -eq 'OK') { 'sem janela' } else { 'antigo' }))
    $t0 = Get-Date
    $comecou = $false
    while (((Get-Date) - $t0).TotalSeconds -lt 60) {
      Start-Sleep -Seconds 3
      if ((Test-Path $logNoite) -and (@(Get-Content $logNoite -Encoding UTF8 | Where-Object { $_.StartsWith($hoje) -and $_.Contains('AGENDAMENTO UNICO - NOITE') }).Count -gt 0)) { $comecou = $true; break }
    }
    if ($comecou) {
      L '  CONFIRMADO: a noite comecou (logs\noite.txt ja tem a linha de hoje). Leva ~30 a 40 min.'
      foreach ($l in @(Get-Content $logNoite -Encoding UTF8 | Select-Object -Last 4)) { L ('    ' + $l) }
    } else {
      L '  ATENCAO: em 60 s a noite NAO escreveu no logs\noite.txt. Avise o Claude.'
      Processos-Relevantes
    }
  } catch { L ('  ERRO ao disparar a noite: {0}' -f (Curto $_.Exception.Message 300)) }
} else {
  L '  Os dois testes falharam: a noite NAO foi disparada pelo Agendador. Avise o Claude.'
}
Gravar
L ''
L ('Diagnostico salvo em {0}' -f $saida)
Gravar

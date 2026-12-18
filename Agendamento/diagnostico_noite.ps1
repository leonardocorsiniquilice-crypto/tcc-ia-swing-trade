# TCC - DIAGNOSTICO da tarefa da noite de 28/10/2026 (codigo 267014 = tarefa interrompida).
# So LE informacoes do Windows (tarefas, registros de eventos). Nao muda nada.
# Resultado: Agendamento\logs\diagnostico_noite.txt
$ErrorActionPreference = 'Continue'
$pastaLogs = Join-Path $PSScriptRoot 'logs'
if (-not (Test-Path $pastaLogs)) { New-Item -ItemType Directory -Path $pastaLogs | Out-Null }
$saida = Join-Path $pastaLogs 'diagnostico_noite.txt'
$ini = New-Object DateTime 2026, 10, 28, 17, 50, 0
$fim = New-Object DateTime 2026, 10, 29, 0, 15, 0
$linhas = New-Object System.Collections.Generic.List[string]
function L([string]$t) { $linhas.Add($t); Write-Host $t }
function Curto($m) { if ($null -eq $m) { return '' }; $s = ($m -replace '\s+', ' ').Trim(); if ($s.Length -gt 450) { $s = $s.Substring(0, 450) + '...' }; return $s }
function Eventos([hashtable]$filtro, [string]$titulo, [scriptblock]$onde = $null) {
  L ''
  L "=== $titulo ==="
  try {
    $ev = @(Get-WinEvent -FilterHashtable $filtro -ErrorAction Stop)
    if ($onde) { $ev = @($ev | Where-Object $onde) }
    if ($ev.Count -eq 0) { L '  (nenhum evento)'; return }
    foreach ($e in ($ev | Sort-Object TimeCreated | Select-Object -First 60)) {
      L ('  {0:dd/MM HH:mm:ss} | {1} | id {2} | {3}' -f $e.TimeCreated, $e.ProviderName, $e.Id, (Curto $e.Message))
    }
  } catch { L ('  (sem eventos ou sem acesso: {0})' -f (Curto $_.Exception.Message)) }
}

L ('DIAGNOSTICO gerado em {0:dd/MM/yyyy HH:mm:ss} | janela: {1:dd/MM HH:mm} ate {2:dd/MM HH:mm}' -f (Get-Date), $ini, $fim)
L ('Computador: {0} | Windows: {1}' -f $env:COMPUTERNAME, [System.Environment]::OSVersion.VersionString)
try { $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime; L ('Ultima inicializacao do Windows: {0:dd/MM/yyyy HH:mm:ss}' -f $boot) } catch { }

L ''
L '=== Tarefas do TCC (configuracao) ==='
try {
  foreach ($t in @(Get-ScheduledTask -TaskPath '\TCC\' -ErrorAction Stop)) {
    $i = $t | Get-ScheduledTaskInfo
    $s = $t.Settings
    L ('  {0}' -f $t.TaskName)
    L ('    estado {0} | ultima {1:dd/MM HH:mm:ss} resultado {2} (0x{2:X}) | proxima {3:dd/MM HH:mm}' -f $t.State, $i.LastRunTime, $i.LastTaskResult, $i.NextRunTime)
    foreach ($a in $t.Actions) { L ('    acao: {0} {1} | pasta: {2}' -f $a.Execute, $a.Arguments, $a.WorkingDirectory) }
    L ('    usuario: {0} | logon: {1} | nivel: {2}' -f $t.Principal.UserId, $t.Principal.LogonType, $t.Principal.RunLevel)
    L ('    limite de tempo: {0} | acordar: {1} | iniciar se perdida: {2} | instancias: {3}' -f $s.ExecutionTimeLimit, $s.WakeToRun, $s.StartWhenAvailable, $s.MultipleInstances)
    L ('    bateria: nao iniciar={0} parar={1} | ocioso: so se ocioso={2} parar ao sair do ocio={3}' -f $s.DisallowStartIfOnBatteries, $s.StopIfGoingOnBatteries, $s.RunOnlyIfIdle, $s.IdleSettings.StopOnIdleEnd)
    L ('    rede: {0} | habilitada: {1}' -f $s.RunOnlyIfNetworkAvailable, $s.Enabled)
  }
} catch { L ('  (nao consegui ler as tarefas: {0})' -f (Curto $_.Exception.Message)) }

try {
  $log = Get-WinEvent -ListLog 'Microsoft-Windows-TaskScheduler/Operational' -ErrorAction Stop
  L ''
  L ('Historico do Agendador de Tarefas ligado: {0}' -f $log.IsEnabled)
} catch { }
Eventos @{ LogName = 'Microsoft-Windows-TaskScheduler/Operational'; StartTime = $ini; EndTime = $fim } `
  'Agendador de Tarefas (eventos das tarefas do TCC)' { $_.Message -like '*TCC*' }
Eventos @{ LogName = 'Windows PowerShell'; StartTime = $ini; EndTime = $fim; Id = 400, 403 } `
  'PowerShell que iniciaram/terminaram (procure rodar_fases.ps1 -Etapa noite)' { $_.Message -like '*rodar_fases*' -or $_.Message -like '*diagnostico*' }
Eventos @{ LogName = 'System'; StartTime = $ini; EndTime = $fim } `
  'Sistema: desligar, reiniciar, suspender, acordar, atualizacoes' {
    ($_.ProviderName -match 'Kernel-Power|Power-Troubleshooter|EventLog|User32|WindowsUpdateClient|Kernel-General|Winlogon') -or ($_.Id -in 41, 42, 107, 1074, 6005, 6006, 6008)
  }
Eventos @{ LogName = 'Microsoft-Windows-Windows Defender/Operational'; StartTime = $ini; EndTime = $fim } `
  'Antivirus (Windows Defender): bloqueios e deteccoes' { $_.Id -in 1006, 1007, 1015, 1116, 1117, 1121, 1122, 1123, 5007 }
Eventos @{ LogName = 'Application'; StartTime = (New-Object DateTime 2026, 10, 28, 17, 55, 0); EndTime = (New-Object DateTime 2026, 10, 28, 18, 30, 0); Level = 1, 2 } `
  'Aplicativos: erros entre 17:55 e 18:30'
Eventos @{ LogName = 'Microsoft-Windows-TaskScheduler/Operational'; StartTime = (New-Object DateTime 2026, 10, 28, 7, 30, 0); EndTime = (New-Object DateTime 2026, 10, 28, 8, 0, 0) } `
  'Para comparar: a tarefa da MANHA de 28/10 (que funcionou)' { $_.Message -like '*TCC*' }

L ''
L ('Arquivos em Agendamento\logs: {0}' -f ((Get-ChildItem $pastaLogs | ForEach-Object { '{0} ({1:dd/MM HH:mm})' -f $_.Name, $_.LastWriteTime }) -join ', '))
$linhas | Out-File -FilePath $saida -Encoding UTF8
Write-Host ''
Write-Host "Pronto. Resultado gravado em: $saida"

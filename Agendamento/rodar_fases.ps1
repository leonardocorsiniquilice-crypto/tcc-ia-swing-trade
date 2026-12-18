# TCC - AGENDAMENTO UNICO: roda as 3 fases em SEQUENCIA (Fase 1 -> Fase 2 -> Fase 3).
#
# Quem chama: o Agendador de Tarefas do Windows (instalar_agendamento.bat).
#   -Etapa noite : depois do fechamento de Nova York (analises; nenhuma ordem)
#   -Etapa manha : antes da abertura de Nova York (checagens e ENVIO das ordens)
#
# O horario se ajusta sozinho ao horario de verao dos EUA (o Brasil nao tem):
#   manha: comeca 2h45 antes da abertura (9h30 em Nova York) -> 7h45 ou 8h45 em Brasilia
#   noite: comeca 3h05 depois do fechamento (16h em Nova York) -> 20h05 ou 21h05 em Brasilia
#          (desde 03/11/2026; antes 1h05). Mais tarde, os agentes ja leem o resultado trimestral
#          divulgado logo depois do fechamento, a teleconferencia com analistas e as primeiras
#          reacoes. (O pos-mercado da IEX termina 1h depois do fechamento: o candle esta completo.)
# A tarefa da manha dispara um pouco antes (7h40) e este script espera ate o horario certo.
# A da noite dispara as 21h05 (sem espera); no horario de verao dos EUA o inicio calculado
# (20h05) ja passou e a noite comeca na hora.
#
# Cada fase roda o SEU proprio agendado_<etapa>.bat (que grava em logs\ da fase) e tem um
# limite de tempo; se passar dele, e encerrada e a proxima fase comeca. Se o mercado ja
# tiver aberto, a etapa da manha das fases que faltam e PULADA (ordem enviada com o
# mercado aberto executaria na hora, fora do combinado). Resumo em Agendamento\logs\.
#
# REPESCAGEM (desde 29/10/2026): uma segunda tarefa roda  -Etapa noite -Repescagem  as
# 23h30 (antes de 03/11/2026, as 20h30). Se a noite de hoje ja terminou (linha "Resumo:" de hoje no logs\noite.txt) ou
# ainda esta rodando (trava logs\noite.trava com um processo vivo), nao faz nada. Senao
# (a tarefa das 21h05 nao rodou ou parou no meio), roda a noite agora. As fases reaproveitam
# as analises ja feitas hoje, entao nada e analisado duas vezes.
# TRAVA: enquanto uma etapa roda, logs\<etapa>.trava guarda o numero do processo; uma
# segunda execucao da mesma etapa ao mesmo tempo e PULADA.
#
# LANCADOR SEM JANELA (desde 29/10/2026, a noite): o Agendador nao chama mais o
# powershell.exe direto. Chama  pythonw.exe iniciar_etapa.pyw <etapa>  (sem console), que
# anota o disparo em logs\disparos.txt, roda este script com -SemConsole -NonInteractive e
# guarda qualquer erro do PowerShell em logs\powershell_<etapa>.txt. Motivo: nas noites de
# 28 e 29/10 a tarefa das 18h ficou "em execucao" sem este script escrever uma linha sequer.
#
# RODADA DE DOMINGO (desde 01/11/2026): as tarefas da noite (21h05 e repescagem 23h30)
# tambem disparam aos domingos. Num domingo (horario de Nova York) cada fase recebe
# --domingo: analisa com os precos ate o ultimo pregao e as noticias do fim de semana, sem
# enviar nada; a manha de segunda usa essas analises e checa so o que surgir depois delas.
#
# Opcoes para teste manual (PowerShell):
#   -Simular     so mostra os horarios e o que seria feito (nao roda nenhuma fase)
#   -Teste       como -Simular, mas grava em logs\teste.txt (teste do Agendador)
#   -SemEspera   nao espera o horario calculado (comeca agora)
#   -Repescagem  (so noite) roda apenas se a noite de hoje nao terminou
#   -SemConsole  nao escreve na tela, so no log (usado pelo lancador sem janela)
param(
  [ValidateSet('noite', 'manha')][string]$Etapa = 'manha',
  [switch]$Simular,
  [switch]$SemEspera,
  [switch]$Repescagem,
  [switch]$Teste,
  [switch]$SemConsole,
  [string]$PastaTCC = '',
  [Nullable[datetime]]$Agora = $null,
  [scriptblock]$Lancador = $null
)
$ErrorActionPreference = 'Stop'

# ------------------------------------------------------------------ configuracao
$FASES = @(
  @{ Nome = 'Fase 1'; LimiteMin = 20 },
  @{ Nome = 'Fase 2'; LimiteMin = 80 },
  @{ Nome = 'Fase 3'; LimiteMin = 80 }
)
$MIN_ANTES_DA_ABERTURA = 165      # 2h45
$MIN_DEPOIS_DO_FECHAMENTO = 185   # 3h05 (desde 03/11/2026; antes 65 = 1h05)
$NOITE_ULTIMA_HORA_NY = 23        # depois das 23h30 de Nova York a noite nao comeca mais

if (-not $PastaTCC) { $PastaTCC = Split-Path -Parent $PSScriptRoot }
$pastaLogs = Join-Path $PSScriptRoot 'logs'
$arquivoLog = Join-Path $pastaLogs ($(if ($Teste) { 'teste.txt' } else { "{0}.txt" -f $Etapa }))
$arquivoTrava = Join-Path $pastaLogs ("{0}.trava" -f $Etapa)

function Agora-Local {
  if ($null -ne $script:Agora) { return [datetime]$script:Agora }
  return Get-Date
}

function Escrever([string]$texto) {
  $linha = "{0:dd/MM/yyyy HH:mm:ss}  {1}" -f (Agora-Local), $texto
  # Primeiro o ARQUIVO, depois a tela: se a tela travar (janela de console clicada ou
  # suspensa), a linha ja ficou gravada.
  if (-not $Simular) {
    if (-not (Test-Path $pastaLogs)) { New-Item -ItemType Directory -Path $pastaLogs | Out-Null }
    Add-Content -Path $arquivoLog -Value $linha -Encoding UTF8
  }
  if (-not $SemConsole) { Write-Host $linha }
}

# Qualquer erro inesperado fica escrito no log (antes, a tarefa so mostrava um codigo).
trap {
  try { Escrever ("ERRO inesperado: {0}" -f $_.Exception.Message) } catch { }
  exit 3
}

# Trava: numero do processo que esta rodando esta etapa agora (ou $null).
function Trava-Ativa {
  if (-not (Test-Path $arquivoTrava)) { return $null }
  try { $numero = [int](((Get-Content -Path $arquivoTrava -TotalCount 1) -split ' ')[0]) }
  catch { return $null }
  if ($numero -eq $PID) { return $null }
  $proc = Get-Process -Id $numero -ErrorAction SilentlyContinue
  if ($proc -and $proc.ProcessName -match '^(powershell|pwsh)$') { return $numero }
  return $null
}

function Criar-Trava {
  if (-not (Test-Path $pastaLogs)) { New-Item -ItemType Directory -Path $pastaLogs | Out-Null }
  Set-Content -Path $arquivoTrava -Value ("{0} {1:dd/MM/yyyy HH:mm:ss}" -f $PID, (Agora-Local)) -Encoding Ascii
}

function Apagar-Trava {
  try {
    if ((Test-Path $arquivoTrava) -and
        ((((Get-Content -Path $arquivoTrava -TotalCount 1) -split ' ')[0]) -eq "$PID")) {
      Remove-Item -Path $arquivoTrava -ErrorAction SilentlyContinue
    }
  } catch { }
}

# A noite de hoje ja terminou? (linha "Resumo:" com a data de hoje no log da noite)
function Noite-De-Hoje-Terminou([datetime]$agoraLocal) {
  if (-not (Test-Path $arquivoLog)) { return $false }
  $hoje = '{0:dd/MM/yyyy}' -f $agoraLocal
  $linhas = @(Get-Content -Path $arquivoLog -Encoding UTF8 |
              Where-Object { $_.StartsWith($hoje) -and $_.Contains('Resumo:') })
  return ($linhas.Count -gt 0)
}

# Converte um horario de Nova York (do dia de hoje em Nova York) para o horario deste computador.
function NovaYork-ParaLocal([datetime]$agoraLocal, [int]$hora, [int]$minuto) {
  $tzNY = [System.TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
  $agoraNY = [System.TimeZoneInfo]::ConvertTime($agoraLocal, $tzNY)
  $alvoNY = New-Object DateTime ($agoraNY.Year, $agoraNY.Month, $agoraNY.Day, $hora, $minuto, 0,
                                 [System.DateTimeKind]::Unspecified)
  return [System.TimeZoneInfo]::ConvertTime($alvoNY, $tzNY, [System.TimeZoneInfo]::Local)
}

# Domingo em Nova York? (a rodada de domingo so existe na etapa da noite)
function E-Domingo-Em-NovaYork([datetime]$agoraLocal) {
  $tzNY = [System.TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
  return ([System.TimeZoneInfo]::ConvertTime($agoraLocal, $tzNY).DayOfWeek -eq [System.DayOfWeek]::Sunday)
}

function Calcular-Horarios([string]$etapa, [datetime]$agoraLocal) {
  if ($etapa -eq 'manha') {
    $abertura = NovaYork-ParaLocal $agoraLocal 9 30
    return @{ Inicio = $abertura.AddMinutes(-$MIN_ANTES_DA_ABERTURA); Limite = $abertura;
              Referencia = 'abertura'; HoraReferencia = $abertura }
  }
  $fechamento = NovaYork-ParaLocal $agoraLocal 16 0
  return @{ Inicio = $fechamento.AddMinutes($MIN_DEPOIS_DO_FECHAMENTO);
            Limite = (NovaYork-ParaLocal $agoraLocal $NOITE_ULTIMA_HORA_NY 30);
            Janela = $fechamento.AddHours(-2);
            Referencia = 'fechamento'; HoraReferencia = $fechamento }
}

# Impede o Windows de entrar em suspensao enquanto este script roda (inclusive na espera).
function Manter-Acordado([bool]$ligar) {
  try {
    if (-not ('TCC.Energia' -as [type])) {
      Add-Type -Namespace TCC -Name Energia -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
    }
    if ($ligar) { [void][TCC.Energia]::SetThreadExecutionState([uint32]'0x80000001') }  # CONTINUOUS | SYSTEM_REQUIRED
    else { [void][TCC.Energia]::SetThreadExecutionState([uint32]'0x80000000') }
  } catch { }
}

# Lanca o agendado_<etapa>.bat da fase escondido e devolve o processo.
function Lancar-Padrao([string]$pasta, [string]$bat, [string]$opcoes = '') {
  $linha = '/c ' + $bat + $(if ($opcoes) { ' ' + $opcoes } else { '' })
  $p = Start-Process -FilePath $env:ComSpec -ArgumentList $linha -WorkingDirectory $pasta `
         -WindowStyle Hidden -PassThru
  $null = $p.Handle   # sem isso o PowerShell 5 as vezes perde o codigo de saida
  return $p
}

function Rodar-Fase($fase, [string]$etapa) {
  $pasta = Join-Path $PastaTCC $fase.Nome
  $bat = "agendado_$etapa.bat"
  if (-not (Test-Path (Join-Path $pasta $bat))) {
    Escrever ("{0}: NAO ENCONTREI {1} na pasta {2}. Fase pulada." -f $fase.Nome, $bat, $pasta)
    return 'SEM_ARQUIVO'
  }
  $inicio = Agora-Local
  $opcoes = if ($etapa -eq 'noite' -and $script:Domingo) { '--domingo' } else { '' }
  if ($Lancador) { $p = & $Lancador $pasta $bat $opcoes } else { $p = Lancar-Padrao $pasta $bat $opcoes }
  $terminou = $p.WaitForExit([int]($fase.LimiteMin * 60 * 1000))
  $minutos = ((Agora-Local) - $inicio).TotalMinutes
  if (-not $terminou) {
    try { & taskkill.exe /PID $p.Id /T /F | Out-Null } catch { }
    Escrever ("{0}: passou do limite de {1} min e foi ENCERRADA. Veja {0}\logs\{2}.txt" -f `
              $fase.Nome, $fase.LimiteMin, $etapa)
    return 'LIMITE_DE_TEMPO'
  }
  $codigo = $p.ExitCode
  $texto = switch ($codigo) { 0 { 'tudo certo' } 1 { 'falha em alguma acao' } 2 { 'nao comecou' } default { 'codigo inesperado' } }
  Escrever ("{0}: terminou em {1:N1} min (codigo {2}: {3})." -f $fase.Nome, $minutos, $codigo, $texto)
  return "CODIGO_$codigo"
}

# ------------------------------------------------------------------ execucao
$agoraLocal = Agora-Local
$h = Calcular-Horarios $Etapa $agoraLocal
$script:Domingo = ($Etapa -eq 'noite') -and (E-Domingo-Em-NovaYork $agoraLocal)
$nomeEtapa = if ($Etapa -eq 'manha') { 'MANHA (checagens e envio das ordens)' } else { 'NOITE (analises)' }
if ($script:Domingo) { $nomeEtapa = 'NOITE DE DOMINGO (analises com as noticias do fim de semana)' }

Escrever ('=' * 70)
Escrever ("AGENDAMENTO UNICO - {0}{1}" -f $nomeEtapa, $(if ($Repescagem) { ' - REPESCAGEM' } else { '' }))
Escrever ("{0} de Nova York hoje: {1:HH:mm} aqui. Inicio previsto: {2:HH:mm}. Fases: {3}." -f `
          $h.Referencia, $h.HoraReferencia, $h.Inicio, (($FASES | ForEach-Object { $_.Nome }) -join ' -> '))

if ($script:Domingo) {
  Escrever 'RODADA DE DOMINGO: cada fase roda com --domingo (nada e enviado); a manha de segunda usa estas analises.'
}
if ($Simular -or $Teste) {
  foreach ($f in $FASES) {
    $existe = Test-Path (Join-Path (Join-Path $PastaTCC $f.Nome) "agendado_$Etapa.bat")
    Escrever ("  {0}: agendado_{1}.bat {2} | limite {3} min" -f $f.Nome, $Etapa,
              $(if ($existe) { 'encontrado' } else { 'NAO ENCONTRADO' }), $f.LimiteMin)
  }
  if ($Teste) {
    Escrever ("TESTE OK: o PowerShell rodou este script (processo {0}, PowerShell {1}, sem console: {2}). Nenhuma fase foi rodada." -f `
              $PID, $PSVersionTable.PSVersion, [bool]$SemConsole)
  } else {
    Escrever 'SIMULACAO: nenhuma fase foi rodada.'
  }
  exit 0
}

if ($Etapa -eq 'noite' -and $agoraLocal -lt $h.Janela) {
  # ex.: o computador ligou depois da meia-noite de Nova York e a tarefa "atrasada" disparou
  Escrever 'Fora do horario da etapa da noite (antes do fechamento de hoje em Nova York): PULADA.'
  exit 2
}
if ($agoraLocal -ge $h.Limite) {
  if ($Etapa -eq 'manha') {
    Escrever 'O mercado de Nova York JA ABRIU: a etapa da manha foi PULADA em todas as fases (nenhuma ordem enviada).'
  } else {
    Escrever 'Tarde demais para a etapa da noite (passou das 23h30 de Nova York): PULADA.'
  }
  exit 2
}

if ($Repescagem) {
  if ($Etapa -ne 'noite') {
    Escrever 'REPESCAGEM so existe para a etapa da noite: nada feito.'
    exit 2
  }
  if (Noite-De-Hoje-Terminou $agoraLocal) {
    Escrever 'REPESCAGEM: a etapa da noite de hoje ja rodou ate o fim. Nada a fazer.'
    exit 0
  }
}
$outro = Trava-Ativa
if ($outro) {
  Escrever ("Esta etapa ja esta rodando em outro processo ({0}): esta execucao foi PULADA." -f $outro)
  exit 0
}
if ($Repescagem) {
  Escrever 'REPESCAGEM: a etapa da noite de hoje NAO terminou (a tarefa das 21h05 nao rodou ou parou no meio). Rodando agora; as fases reaproveitam o que ja foi feito hoje.'
  $SemEspera = [switch]$true
}

Manter-Acordado $true
$codigoSaida = 0
Criar-Trava
try {
  if (-not $SemEspera -and $agoraLocal -lt $h.Inicio) {
    $segundos = [int][Math]::Ceiling(($h.Inicio - $agoraLocal).TotalSeconds)
    Escrever ("Esperando {0} min ate {1:HH:mm}..." -f [int][Math]::Ceiling($segundos / 60), $h.Inicio)
    Start-Sleep -Seconds $segundos
  }
  $comecou = Agora-Local
  $resultados = @()
  foreach ($f in $FASES) {
    if ($Etapa -eq 'manha' -and (Agora-Local) -ge $h.Limite) {
      Escrever ("{0}: o mercado JA ABRIU - etapa da manha PULADA (nenhuma ordem enviada)." -f $f.Nome)
      $resultados += "{0}=PULADA_MERCADO_ABERTO" -f $f.Nome
      $codigoSaida = 1
      continue
    }
    Escrever ("{0}: comecando agendado_{1}.bat ..." -f $f.Nome, $Etapa)
    $r = Rodar-Fase $f $Etapa
    $resultados += "{0}={1}" -f $f.Nome, $r
    if ($r -ne 'CODIGO_0') { $codigoSaida = 1 }
  }
  $fim = Agora-Local
  Escrever ("Resumo: {0}" -f ($resultados -join ' | '))
  if ($Etapa -eq 'manha') {
    Escrever ("Concluido em {0:N0} min, {1:N0} min antes da abertura." -f `
              ($fim - $comecou).TotalMinutes, ($h.Limite - $fim).TotalMinutes)
  } else {
    Escrever ("Concluido em {0:N0} min." -f ($fim - $comecou).TotalMinutes)
  }
} finally {
  Apagar-Trava
  Manter-Acordado $false
}
exit $codigoSaida

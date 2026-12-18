"""
TCC - LANCADOR SEM JANELA do agendamento unico (desde 29/10/2026).

O Agendador de Tarefas do Windows chama:
    pythonw.exe iniciar_etapa.pyw noite                  (21h05; antes de 03/11/2026, 18h00)
    pythonw.exe iniciar_etapa.pyw noite --repescagem     (23h30; antes de 03/11/2026, 20h30)
    pythonw.exe iniciar_etapa.pyw manha                  (07h40)
    pythonw.exe iniciar_etapa.pyw noite --teste          (teste do diagnostico)

Por que existe: nas noites de 28 e 29/10/2026 a tarefa das 18h ficou "em execucao" por horas
sem que o rodar_fases.ps1 escrevesse uma unica linha de log (de manha, com o mesmo script,
funcionou). O powershell.exe chamado direto pelo Agendador abre uma janela de console que so
depois se esconde; com o usuario usando o computador, essa janela pode ganhar o foco ou ser
clicada (um clique numa janela de console PAUSA o programa ate apertar Esc), e o script fica
parado para sempre. Aqui:
  - o pythonw.exe nao tem janela, e o PowerShell e criado SEM janela de console desde o
    inicio (CREATE_NO_WINDOW) e com -NonInteractive (qualquer pergunta vira erro, nunca
    espera resposta);
  - o rodar_fases.ps1 roda com -SemConsole (escreve so no log);
  - cada disparo fica anotado em logs\\disparos.txt (inicio, processo, fim e codigo), e
    qualquer mensagem de erro do PowerShell vai para logs\\powershell_<etapa>.txt;
  - se o PowerShell passar de 4h40 (o Agendador encerra a tarefa em 5h), o lancador encerra
    o PowerShell E as fases que ele abriu, e anota no log.
So usa a biblioteca padrao do Python.
"""
import datetime
import os
import subprocess
import sys

PASTA = os.path.dirname(os.path.abspath(__file__))
PASTA_LOGS = os.path.join(PASTA, "logs")
SCRIPT = os.path.join(PASTA, "rodar_fases.ps1")
LIMITE_SEGUNDOS = 4 * 3600 + 40 * 60
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
OPCOES = {"--repescagem": "-Repescagem", "--teste": "-Teste", "--sem-espera": "-SemEspera"}


def agora():
    return datetime.datetime.now()


def registrar(texto, pasta_logs=None):
    """Acrescenta uma linha em logs\\disparos.txt. Nunca levanta excecao."""
    pasta_logs = pasta_logs or PASTA_LOGS
    try:
        os.makedirs(pasta_logs, exist_ok=True)
        with open(os.path.join(pasta_logs, "disparos.txt"), "a", encoding="utf-8") as f:
            f.write(f"{agora():%d/%m/%Y %H:%M:%S}  {texto}\n")
    except OSError:
        pass


def caminho_powershell():
    raiz = os.environ.get("SystemRoot") or r"C:\Windows"
    candidato = os.path.join(raiz, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return candidato if os.path.exists(candidato) else "powershell.exe"


def montar_comando(argv, powershell=None, script=None):
    """['noite', '--repescagem'] -> linha de comando do PowerShell. ValueError se invalido."""
    if not argv or argv[0] not in ("noite", "manha"):
        raise ValueError("a primeira opcao deve ser noite ou manha")
    extras = []
    for opcao in argv[1:]:
        if opcao not in OPCOES:
            raise ValueError(f"opcao desconhecida: {opcao}")
        extras.append(OPCOES[opcao])
    if "-Repescagem" in extras and argv[0] != "noite":
        raise ValueError("--repescagem so existe para a noite")
    return [powershell or caminho_powershell(), "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", script or SCRIPT,
            "-Etapa", argv[0], "-SemConsole", *extras]


def encerrar_arvore(pid):
    """Encerra o PowerShell e tudo o que ele abriu (as fases)."""
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=SEM_JANELA, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def main(argv=None, comando=None, pasta_logs=None, limite=LIMITE_SEGUNDOS):
    argv = list(sys.argv[1:] if argv is None else argv)
    pasta_logs = pasta_logs or PASTA_LOGS
    rotulo = " ".join(argv) or "(sem opcoes)"
    try:
        cmd = comando or montar_comando(argv)
    except ValueError as erro:
        registrar(f"ERRO: {erro} ({rotulo}). Nada foi rodado.", pasta_logs)
        return 2
    registrar(f"DISPARO {rotulo} (lancador sem janela, processo {os.getpid()})", pasta_logs)
    etapa = argv[0] if argv and argv[0] in ("noite", "manha") else "etapa"
    saida_ps = os.path.join(pasta_logs, f"powershell_{etapa}.txt")
    try:
        with open(saida_ps, "a", encoding="utf-8", errors="replace") as saida:
            saida.write(f"--- {agora():%d/%m/%Y %H:%M:%S} {rotulo}\n")
            saida.flush()
            processo = subprocess.Popen(cmd, cwd=PASTA, stdin=subprocess.DEVNULL, stdout=saida,
                                        stderr=subprocess.STDOUT, creationflags=SEM_JANELA)
            registrar(f"PowerShell iniciado (processo {processo.pid})", pasta_logs)
            try:
                codigo = processo.wait(timeout=limite)
            except subprocess.TimeoutExpired:
                encerrar_arvore(processo.pid)
                try:
                    processo.kill()
                except OSError:
                    pass
                registrar(f"PASSOU DO LIMITE de {limite // 60} min: PowerShell e fases encerrados "
                          f"({rotulo}).", pasta_logs)
                return 4
    except OSError as erro:
        registrar(f"ERRO ao iniciar o PowerShell: {erro} ({rotulo}).", pasta_logs)
        return 3
    registrar(f"FIM {rotulo}: codigo {codigo}", pasta_logs)
    return codigo


if __name__ == "__main__":
    sys.exit(main())

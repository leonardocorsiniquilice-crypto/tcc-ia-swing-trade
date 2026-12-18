"""
FASE 1 - pequenas funcoes usadas por mais de um arquivo (as mesmas das Fases 2 e 3,
sem a parte do TradingAgents, que a Fase 1 nao usa).
Nada aqui usa rede, Alpaca ou modelo.
"""
import os
import re
from pathlib import Path

# As 7 acoes do experimento (as "7 Magnificas"), na ordem em que sao mostradas ao modelo.
ATIVOS_PADRAO = ("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA")

# Nomes de variaveis que guardam chaves: nunca aparecem na tela nem nos arquivos.
NOMES_SECRETOS = ("GOOGLE_API_KEY", "GEMINI_API_KEY", "ALPACA_API_KEY",
                  "ALPACA_SECRET_KEY", "FRED_API_KEY", "ANTHROPIC_API_KEY")

# Linhas do .env da versao antiga da Fase 1 que NAO sao mais usadas (o programa avisa).
LINHAS_ANTIGAS = ("GEMINI_MODEL", "GEMINI_FALLBACK_MODEL", "LLM_PROVIDER", "CLAUDE_MODEL",
                  "MAX_POSITIONS", "LOG_PATH", "TRADE_SYMBOL", "TRADE_QTY")

_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def vazia(valor):
    """True se a variavel esta vazia ou ainda com o texto de exemplo do .env.example."""
    v = (valor or "").strip()
    return (not v) or v.lower().startswith(("cole_", "sua_", "seu_"))


def esconder_chaves(texto):
    """Troca qualquer chave do .env por *** (usar em toda mensagem de erro mostrada)."""
    texto = str(texto)
    for nome in NOMES_SECRETOS:
        valor = (os.getenv(nome) or "").strip()
        if len(valor) >= 6:
            texto = texto.replace(valor, "***")
    return texto


def ticker_valido(ticker):
    return bool(_TICKER.match(ticker or ""))


def lista_de_ativos(argumentos, valor_env=None):
    """
    Decide quais acoes analisar: as da linha de comando; senao as do .env
    (TRADE_SYMBOLS, separadas por virgula); senao as 7 padrao.
    Tira repetidas (mantendo a ordem) e levanta ValueError se algum ticker for estranho.
    """
    if argumentos:
        brutos = list(argumentos)
    elif (valor_env or "").strip():
        brutos = valor_env.split(",")
    else:
        brutos = list(ATIVOS_PADRAO)
    ativos = []
    for item in brutos:
        t = item.strip().upper()
        if not t:
            continue
        if not ticker_valido(t):
            raise ValueError(f"ticker invalido: {item!r}")
        if t not in ativos:
            ativos.append(t)
    if not ativos:
        raise ValueError("nenhuma acao para analisar")
    return ativos


def preparar_ambiente(pasta):
    """
    Le o .env da pasta. A chave do Gemini pode estar em GOOGLE_API_KEY (como nas Fases 2
    e 3) ou em GEMINI_API_KEY (como no .env antigo da Fase 1): o programa aceita as duas.
    """
    from dotenv import load_dotenv

    pasta = Path(pasta)
    load_dotenv(pasta / ".env")
    if vazia(os.getenv("GOOGLE_API_KEY")) and not vazia(os.getenv("GEMINI_API_KEY")):
        os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]


def chave_gemini():
    """A chave do Gemini (GOOGLE_API_KEY ou GEMINI_API_KEY), ou '' se nao houver."""
    for nome in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        valor = (os.getenv(nome) or "").strip()
        if not vazia(valor):
            return valor
    return ""


def linhas_antigas_no_env():
    """Variaveis da versao antiga que ainda estao no .env (sao ignoradas)."""
    return [n for n in LINHAS_ANTIGAS if (os.getenv(n) or "").strip()]


def inteiro_do_env(nome, padrao):
    """Le um numero inteiro do ambiente; valor invalido volta ao padrao."""
    try:
        return int(str(os.getenv(nome, "")).strip() or padrao)
    except ValueError:
        return padrao


def decimal_do_env(nome, padrao):
    try:
        return float(str(os.getenv(nome, "")).strip().replace(",", ".") or padrao)
    except ValueError:
        return padrao

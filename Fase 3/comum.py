"""
FASE 3 - pequenas funcoes usadas por mais de um arquivo (iguais as da Fase 2).
Nada aqui usa rede, Alpaca ou modelo.
"""
import os
import re
from pathlib import Path

# As 7 acoes do experimento (as "7 Magnificas"), na ordem em que sao analisadas.
ATIVOS_PADRAO = ("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA")

# Nomes de variaveis que guardam chaves: nunca aparecem na tela nem nos arquivos.
NOMES_SECRETOS = ("GOOGLE_API_KEY", "GEMINI_API_KEY", "ALPACA_API_KEY",
                  "ALPACA_SECRET_KEY", "FRED_API_KEY")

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
    Le o .env da pasta e prepara as variaveis do TradingAgents. Precisa ser chamada
    ANTES de importar o tradingagents (ele le estas variaveis ao ser importado).
    Tudo da Fase 3 fica dentro da pasta (nada vai para a pasta do usuario do Windows).
    """
    from dotenv import load_dotenv  # instalado junto com o TradingAgents

    pasta = Path(pasta)
    load_dotenv(pasta / ".env")
    # O TradingAgents le a chave do Gemini em GOOGLE_API_KEY.
    if not os.getenv("GOOGLE_API_KEY") and os.getenv("GEMINI_API_KEY"):
        os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
    # Com as duas variaveis iguais, o Google avisa "Both ... are set"; deixa so uma.
    if os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_API_KEY") == os.getenv("GOOGLE_API_KEY"):
        os.environ.pop("GEMINI_API_KEY", None)
    os.environ.setdefault("TRADINGAGENTS_RESULTS_DIR", str(pasta / "resultados"))
    os.environ.setdefault("TRADINGAGENTS_CACHE_DIR", str(pasta / "cache"))
    os.environ.setdefault("TRADINGAGENTS_MEMORY_LOG_PATH",
                          str(pasta / "memoria" / "trading_memory.md"))
    # Sem aviso de "nova versao" nem checagem de atualizacao (nada e enviado sobre as rodadas).
    os.environ.setdefault("TRADINGAGENTS_NO_UPDATE_CHECK", "1")
    limpar_exemplos_do_env()


def sec_agente_e_exemplo(valor):
    """True se o SEC_EDGAR_USER_AGENT ainda e o texto de exemplo do .env.example."""
    v = (valor or "").strip().lower()
    return (not v) or "seu@email" in v or "seu nome" in v or vazia(v)


def limpar_exemplos_do_env():
    """
    Variaveis OPCIONAIS que ficaram com o texto de exemplo (cole_..., Seu Nome ...)
    sao apagadas do ambiente: para o TradingAgents "vazia" significa "nao configurada"
    (ele usa o padrao ou pula o dado), enquanto um texto de exemplo viraria uma chave
    falsa e causaria erro.
    """
    for nome in ("FRED_API_KEY", "ALPHA_VANTAGE_API_KEY", "TYPESAFE_API_KEY"):
        if vazia(os.environ.get(nome)):
            os.environ.pop(nome, None)
    if "SEC_EDGAR_USER_AGENT" in os.environ and sec_agente_e_exemplo(
            os.environ["SEC_EDGAR_USER_AGENT"]):
        os.environ.pop("SEC_EDGAR_USER_AGENT", None)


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

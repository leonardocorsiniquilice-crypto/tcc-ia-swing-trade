"""
FASE 2 - VERIFICADOR: confere chaves e conexoes ANTES de rodar os agentes.

    python verificar_tudo.py

Nao roda os agentes e nao envia ordens. Faz so: ler o .env, uma consulta a conta
Alpaca, uma pergunta minima ao Gemini (menos de 1 chamada do limite diario) e uma
visita a cada fonte de dados que o TradingAgents usa. Mostra [OK], [AVISO] ou
[FALHA], e o que fazer. As chaves NUNCA aparecem na tela.

  [OK]    funcionando
  [AVISO] nao impede de rodar (e um dado opcional ou uma recomendacao)
  [FALHA] precisa ser corrigido antes de rodar
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

PASTA = Path(__file__).resolve().parent

for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

from comum import (  # noqa: E402
    ATIVOS_PADRAO,
    esconder_chaves,
    preparar_ambiente,
    sec_agente_e_exemplo,
    vazia,
)

OK, AVISO, FALHA = "OK", "AVISO", "FALHA"

UA_OFICIAL = "tradingagents/0.2 (+https://github.com/TauricResearch/TradingAgents)"
URL_SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
URL_SEC_DADOS = "https://data.sec.gov/submissions/CIK0001318605.json"
URL_STOCKTWITS = "https://api.stocktwits.com/api/2/streams/symbol/TSLA.json"
URL_REDDIT = "https://www.reddit.com/r/stocks/search.rss?q=TSLA&restrict_sr=on&sort=new&t=week"
URL_FRED = "https://api.stlouisfed.org/fred/series/observations"
URL_POLYMARKET = "https://gamma-api.polymarket.com/markets"

LINK_GEMINI = "https://aistudio.google.com/apikey"
LINK_FRED = "https://fred.stlouisfed.org/docs/api/api_key.html"


def _erro_curto(erro, limite=300):
    return f"{type(erro).__name__}: {esconder_chaves(str(erro))[:limite]}"


def _e_problema_de_rede(erro):
    t = f"{type(erro).__name__} {erro}".lower()
    return any(m in t for m in ("getaddrinfo", "name resolution", "nameresolution",
                                "name or service", "connectionerror", "max retries",
                                "timed out", "timeout", "connection", "proxy"))


# ----------------------------------------------------------- acesso a rede
def _http_padrao(url, headers=None, params=None, timeout=20):
    import requests
    resposta = requests.get(url, headers=headers or {}, params=params, timeout=timeout,
                            stream=True)
    try:
        return SimpleNamespace(status_code=resposta.status_code)
    finally:
        resposta.close()


def _gemini_padrao(modelo):
    """Uma pergunta minima ao modelo, do mesmo jeito que o TradingAgents cria o dele."""
    from tradingagents.default_config import build_default_config
    from tradingagents.llm_clients import create_tier_client

    config = build_default_config()
    config.update({"llm_provider": "google", "quick_think_llm": modelo,
                   "deep_think_llm": modelo, "llm_max_retries": 1})
    llm = create_tier_client(config, "quick").get_llm()
    resposta = llm.invoke("Reply with the single word: ok")
    return str(getattr(resposta, "content", resposta))[:60]


def _yahoo_padrao():
    import yfinance
    tabela = yfinance.Ticker("TSLA").history(period="5d")
    return len(tabela)


def contexto_padrao():
    return SimpleNamespace(http=_http_padrao, gemini=_gemini_padrao, yahoo=_yahoo_padrao,
                           python=sys.version_info, pasta=PASTA)


# ------------------------------------------------------------------ checagens
class Relatorio:
    def __init__(self, imprimir=True):
        self.itens, self.imprimir = [], imprimir

    def add(self, nivel, titulo, detalhe="", dica=""):
        self.itens.append((nivel, titulo, detalhe, dica))
        if self.imprimir:
            print(f"[{nivel}] {titulo}" + (f" - {detalhe}" if detalhe else ""))
            if dica:
                for linha in dica.split("\n"):
                    print(f"        -> {linha}")

    def contar(self, nivel):
        return sum(1 for i in self.itens if i[0] == nivel)


def checar_python_e_pacotes(rel, ctx):
    v = ctx.python
    if (v[0], v[1]) < (3, 11):
        rel.add(FALHA, "Python", f"{v[0]}.{v[1]}.{v[2]} (precisa 3.11 ou mais novo)",
                "Instale o Python 3.11+ e recrie o ambiente virtual.")
    else:
        rel.add(OK, "Python", f"{v[0]}.{v[1]}.{v[2]}")
    try:
        import tradingagents
        versao = getattr(tradingagents, "__version__", "?")
        if versao == "0.7.0":
            rel.add(OK, "TradingAgents", f"versao {versao} (a do experimento)")
        else:
            rel.add(AVISO, "TradingAgents", f"versao {versao}; o experimento usa a 0.7.0",
                    "Anote a versao no TCC. Resultados de versoes diferentes nao se misturam.")
    except ImportError:
        rel.add(FALHA, "TradingAgents", "nao instalado neste ambiente virtual",
                "Ligue o venv do TradingAgents (veja o LEIA_ME.txt).")
    try:
        import alpaca
        versao = getattr(alpaca, "__version__", "") or "instalado"
        rel.add(OK, "alpaca-py", versao)
    except ImportError:
        rel.add(FALHA, "alpaca-py", "nao instalado", "Rode:  pip install alpaca-py")
    try:
        import pytest  # noqa: F401
        rel.add(OK, "pytest", "instalado (so serve para rodar os testes)")
    except ImportError:
        rel.add(AVISO, "pytest", "nao instalado (so serve para rodar os testes)",
                "Se quiser rodar os testes:  pip install pytest")


def checar_pastas(rel, ctx):
    pasta = ctx.pasta
    if not (pasta / ".env").is_file():
        rel.add(FALHA, "Arquivo .env", "nao existe nesta pasta",
                "Copie .env.example para .env e preencha as chaves (veja o LEIA_ME.txt).")
    else:
        rel.add(OK, "Arquivo .env", "encontrado")
    for nome in ("resultados", "cache", "memoria"):
        try:
            alvo = pasta / nome
            alvo.mkdir(exist_ok=True)
            teste = alvo / ".teste_escrita"
            teste.write_text("ok", encoding="utf-8")
            teste.unlink()
        except OSError as erro:
            rel.add(FALHA, f"Pasta {nome}", f"nao consigo escrever: {_erro_curto(erro)}")
            return
    rel.add(OK, "Pastas de trabalho", "resultados, cache e memoria gravaveis")
    memoria = pasta / "memoria" / "trading_memory.md"
    if memoria.is_file() and memoria.stat().st_size > 0:
        rel.add(AVISO, "Memoria dos agentes",
                f"ja tem conteudo ({memoria.stat().st_size} bytes)",
                "Os agentes lembram das decisoes anteriores. Se isso veio de TESTES, mova a "
                "pasta 'memoria' para outro lugar antes da coleta oficial.")


def checar_chaves(rel):
    """Devolve o dicionario de quais chaves obrigatorias estao ok."""
    ok = {}
    for nome, dica in (
        ("GOOGLE_API_KEY", f"Crie gratis em {LINK_GEMINI} (Create API key) e cole no .env."),
        ("ALPACA_API_KEY", "No site da Alpaca, na conta PAPER da Fase 2: gerar chaves da API."),
        ("ALPACA_SECRET_KEY", "Aparece uma unica vez ao gerar as chaves; se perdeu, gere de novo."),
    ):
        valor = os.getenv(nome)
        if vazia(valor):
            rel.add(FALHA, nome, "vazia ou ainda com o texto de exemplo", dica)
            ok[nome] = False
        else:
            rel.add(OK, nome, "preenchida")
            ok[nome] = True
    if ok.get("ALPACA_API_KEY") and not os.getenv("ALPACA_API_KEY", "").strip().startswith("PK"):
        rel.add(AVISO, "ALPACA_API_KEY",
                "nao comeca com PK (chaves da conta PAPER comecam com PK)",
                "Confira se nao colou a chave de uma conta real (AK). O programa usa "
                "sempre conta PAPER e a chave real nao funcionaria.")
    if vazia(os.getenv("ALPACA_CONTA_ESPERADA")):
        rel.add(AVISO, "ALPACA_CONTA_ESPERADA", "vazia",
                "Para o --enviar ela e obrigatoria: rode o ensaio, veja o 'Numero' da conta, "
                "confira no site da Alpaca que e a conta da Fase 2 e copie para o .env.")
    else:
        rel.add(OK, "ALPACA_CONTA_ESPERADA", "preenchida")
    if "SEC_EDGAR_USER_AGENT" in os.environ and not sec_agente_e_exemplo(
            os.environ.get("SEC_EDGAR_USER_AGENT")):
        rel.add(OK, "SEC_EDGAR_USER_AGENT", "preenchido (sem chave: so identifica voce)")
    else:
        rel.add(AVISO, "SEC_EDGAR_USER_AGENT", "nao preenchido: usando o padrao do programa",
                "Funciona, mas a SEC pede que cada pessoa se identifique. No .env escreva, "
                "por exemplo:  SEC_EDGAR_USER_AGENT=Seu Nome seuemail@exemplo.com  "
                "(use o SEU nome e e-mail).")
    valor_env = (os.getenv("POSITION_SIZE_USD") or "").strip()
    if valor_env:
        try:
            valor = float(valor_env.replace(",", "."))
        except ValueError:
            valor = None
        if valor is None or valor <= 0:
            rel.add(FALHA, "POSITION_SIZE_USD", f"valor invalido: {valor_env!r}",
                    "Use so o numero, por exemplo  POSITION_SIZE_USD=1000  (ou apague a linha).")
        elif valor != 1000:
            rel.add(AVISO, "POSITION_SIZE_USD", f"esta em US$ {valor:,.0f} (o combinado e 1000)",
                    "Se nao foi de proposito, apague a linha ou troque para 1000 no .env.")
        else:
            rel.add(OK, "POSITION_SIZE_USD", "US$ 1.000 por compra")
    if vazia(os.getenv("FRED_API_KEY")):
        rel.add(AVISO, "FRED_API_KEY", "nao preenchida: o dado de macroeconomia sera pulado",
                f"Chave gratuita (cadastro com e-mail) em {LINK_FRED} -> Request API Key.")
    else:
        rel.add(OK, "FRED_API_KEY", "preenchida")
    return ok


def checar_alpaca(rel, ctx, Corretora):
    try:
        corretora = Corretora()
        conta = corretora.conta()
    except Exception as erro:  # noqa: BLE001
        texto = _erro_curto(erro)
        dica = ("Confira as DUAS chaves da conta PAPER da Fase 2 (sem espacos sobrando)."
                if any(m in texto.lower() for m in ("unauthorized", "forbidden", "401", "403"))
                else "Veja a mensagem acima; se for de rede, confira a internet.")
        rel.add(FALHA, "Alpaca - conexao", texto, dica)
        return
    rel.add(OK, "Alpaca - conexao", f"conta {conta['numero']} | status {conta['status']} | "
            f"caixa US$ {conta['caixa']:,.2f} | patrimonio US$ {conta['patrimonio']:,.2f}")
    esperada = (os.getenv("ALPACA_CONTA_ESPERADA") or "").strip()
    if esperada and esperada != conta["numero"]:
        rel.add(FALHA, "Alpaca - conta esperada",
                f"as chaves sao da conta {conta['numero']}, mas o .env espera {esperada}",
                "Chaves de outra conta (outra fase?). Troque as chaves ou o numero esperado.")
    elif esperada:
        rel.add(OK, "Alpaca - conta esperada", "confere com o .env")
    if conta["bloqueada"] or conta["status"].upper() != "ACTIVE":
        rel.add(FALHA, "Alpaca - situacao da conta", f"status {conta['status']}, bloqueada="
                f"{conta['bloqueada']}", "Veja a conta no site da Alpaca.")
    try:
        posicoes = corretora.posicoes()
        rel.add(OK, "Alpaca - posicoes", ", ".join(f"{s} {p['qty']:g}" for s, p in posicoes.items())
                if posicoes else "nenhuma posicao aberta")
    except Exception as erro:  # noqa: BLE001
        rel.add(FALHA, "Alpaca - posicoes", _erro_curto(erro))
    try:
        relogio = corretora.relogio()
        rel.add(OK, "Alpaca - relogio do mercado", "ABERTO agora" if relogio["aberto"]
                else "fechado agora")
    except Exception as erro:  # noqa: BLE001
        rel.add(AVISO, "Alpaca - relogio do mercado", _erro_curto(erro))
    sem_preco = []
    for ativo in ATIVOS_PADRAO:
        try:
            if not corretora.ultimo_preco(ativo):
                sem_preco.append(ativo)
        except Exception:  # noqa: BLE001
            sem_preco.append(ativo)
    if sem_preco:
        rel.add(FALHA, "Alpaca - precos das 7 acoes",
                f"sem preco para: {', '.join(sem_preco)}",
                "Sem preco de referencia o programa nao compra. Tente de novo mais tarde.")
    else:
        rel.add(OK, "Alpaca - precos das 7 acoes", "ultimo fechamento obtido para todas")
    try:
        from datetime import datetime

        import pytz
        hoje = datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d")
        pregao = corretora.dia_de_pregao(hoje)
        rel.add(OK, "Alpaca - calendario", f"{hoje} (Nova York) "
                + ("e dia de pregao" if pregao else "NAO e dia de pregao (fim de semana/feriado)"))
    except Exception as erro:  # noqa: BLE001
        rel.add(AVISO, "Alpaca - calendario", _erro_curto(erro),
                "Sem o calendario o --enviar se recusa a enviar (use --forcar se precisar).")


def checar_gemini(rel, ctx):
    modelo = (os.getenv("MODELO_GEMINI") or "gemini-3.5-flash-lite").strip()
    try:
        resposta = ctx.gemini(modelo)
        rel.add(OK, "Gemini", f"modelo {modelo} respondeu ({resposta.strip()[:20] or 'vazio'})")
    except Exception as erro:  # noqa: BLE001
        texto = _erro_curto(erro)
        baixo = texto.lower()
        if _e_problema_de_rede(erro):
            dica = "Parece problema de internet/rede (ou bloqueio). Tente de novo."
        elif any(m in baixo for m in ("api_key_invalid", "api key not valid", "401", "403",
                                      "permission", "unauthenticated")):
            dica = f"A GOOGLE_API_KEY parece invalida. Crie outra em {LINK_GEMINI}."
        elif any(m in baixo for m in ("404", "not found", "not supported")):
            dica = (f"O Gemini nao aceitou o nome do modelo '{modelo}'. Confira MODELO_GEMINI "
                    "no .env (deixe a linha vazia para usar o padrao).")
        elif any(m in baixo for m in ("429", "quota", "resource_exhausted", "resourceexhausted")):
            dica = ("Limite do Gemini atingido. Espere alguns minutos; se for o limite do dia, "
                    "ele zera a meia-noite do horario do Pacifico (EUA).")
        else:
            dica = "Veja a mensagem acima."
        rel.add(FALHA, "Gemini", texto, dica)


def _checar_url(rel, ctx, titulo, url, ok_msg, dica_http, headers=None, params=None,
                nivel_falha=AVISO, dica_rede=""):
    """Visita um endereco. dica_http: quando ele responde com erro; dica_rede: quando nao responde."""
    try:
        resposta = ctx.http(url, headers=headers, params=params, timeout=20)
        if 200 <= resposta.status_code < 300:
            rel.add(OK, titulo, ok_msg)
        else:
            rel.add(nivel_falha, titulo, f"respondeu HTTP {resposta.status_code}", dica_http)
        return resposta.status_code
    except Exception as erro:  # noqa: BLE001
        dica = dica_rede or "Sem conexao com este site agora (internet ou bloqueio)."
        if not _e_problema_de_rede(erro):
            dica = dica_http
        rel.add(nivel_falha, titulo, _erro_curto(erro, 160), dica)
        return None


def checar_fontes(rel, ctx):
    # Yahoo Finance: precos, indicadores e noticias (OBRIGATORIA)
    try:
        linhas = ctx.yahoo()
        if linhas and linhas > 0:
            rel.add(OK, "Yahoo Finance (precos/noticias)", f"{linhas} dias de TSLA obtidos")
        else:
            rel.add(FALHA, "Yahoo Finance (precos/noticias)", "voltou vazio",
                    "Sem o Yahoo os analistas ficam sem dados. Tente de novo em alguns minutos "
                    "(ele as vezes limita acessos); atualize com  pip install -U yfinance.")
    except Exception as erro:  # noqa: BLE001
        rel.add(FALHA, "Yahoo Finance (precos/noticias)", _erro_curto(erro),
                "Sem o Yahoo os analistas ficam sem dados. Tente de novo em alguns minutos.")

    ua_sec = os.getenv("SEC_EDGAR_USER_AGENT", "").strip() or \
        "TradingAgents/0.7.0 (contact@example.com)"
    _checar_url(rel, ctx, "SEC EDGAR (balancos)", URL_SEC_DADOS, "acessivel",
                "Dado opcional: se falhar, o analista usa so o Yahoo para os fundamentos.",
                headers={"User-Agent": ua_sec})
    _checar_url(rel, ctx, "SEC EDGAR (lista de tickers)", URL_SEC_TICKERS, "acessivel",
                "A SEC recusa identificacao sem e-mail. Preencha SEC_EDGAR_USER_AGENT no .env "
                "com SEU nome e e-mail.", headers={"User-Agent": ua_sec})
    _checar_url(rel, ctx, "StockTwits (sentimento)", URL_STOCKTWITS, "acessivel",
                "Dado opcional: o analista de sentimento usa as outras fontes.",
                headers={"User-Agent": UA_OFICIAL, "Accept": "application/json"})
    _checar_url(rel, ctx, "Reddit (sentimento)", URL_REDDIT, "acessivel",
                "Dado opcional: o analista de sentimento usa as outras fontes.",
                headers={"User-Agent": UA_OFICIAL})

    chave_fred = os.getenv("FRED_API_KEY", "").strip()
    if chave_fred and not vazia(chave_fred):
        _checar_url(
            rel, ctx, "FRED (macroeconomia)", URL_FRED, "chave aceita",
            "Dado opcional. Se for HTTP 400, a chave esta errada (32 caracteres, sem "
            "espacos): gere outra no site do FRED.",
            params={"series_id": "DGS10", "api_key": chave_fred, "file_type": "json",
                    "limit": 1})
    _checar_url(rel, ctx, "Polymarket (mercados de previsao)", URL_POLYMARKET, "acessivel",
                "Dado opcional: se falhar, os agentes seguem sem ele.",
                params={"limit": 1},
                dica_rede=("Dado opcional. A Polymarket esta bloqueada no Brasil desde "
                                 "abril/2026, o que provavelmente causa esta falha. "
                                 "Pode ignorar: os agentes seguem sem esse dado."))


def verificar(ctx=None, Corretora=None, imprimir=True):
    """Roda todas as checagens e devolve o Relatorio."""
    ctx = ctx or contexto_padrao()
    rel = Relatorio(imprimir)
    if imprimir:
        print("=== FASE 2 - verificacao de chaves e conexoes ===\n")
    checar_python_e_pacotes(rel, ctx)
    checar_pastas(rel, ctx)
    chaves = checar_chaves(rel)
    if Corretora is None:
        try:
            from corretora import Corretora
        except ImportError:
            Corretora = None
    if chaves.get("ALPACA_API_KEY") and chaves.get("ALPACA_SECRET_KEY") and Corretora:
        checar_alpaca(rel, ctx, Corretora)
    else:
        rel.add(AVISO, "Alpaca - conexao", "pulada (chaves ou biblioteca faltando)")
    if chaves.get("GOOGLE_API_KEY"):
        checar_gemini(rel, ctx)
    else:
        rel.add(AVISO, "Gemini", "pulado (falta a GOOGLE_API_KEY)")
    checar_fontes(rel, ctx)
    return rel


def main():
    preparar_ambiente(PASTA)
    rel = verificar()
    falhas, avisos = rel.contar(FALHA), rel.contar(AVISO)
    print("\n" + "=" * 60)
    print(f"Resultado: {rel.contar(OK)} OK | {avisos} aviso(s) | {falhas} falha(s)")
    if falhas:
        print("Corrija as linhas [FALHA] acima e rode este verificador de novo.")
        return 1
    print("Nada impede o ENSAIO:  python executar_fase2.py")
    if any(i[1] == "ALPACA_CONTA_ESPERADA" and i[0] == AVISO for i in rel.itens):
        print("Para o --enviar falta preencher ALPACA_CONTA_ESPERADA no .env (veja acima).")
    if avisos:
        print("Os [AVISO] sao opcionais: o programa roda mesmo assim.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

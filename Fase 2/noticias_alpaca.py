"""
FASE 2 - noticias da empresa de DUAS fontes (desde 03/11/2026, versao N1):
  1. Yahoo Finance: a fonte oficial do TradingAgents (a mesma de antes, sem mudanca);
  2. Benzinga, pela API de noticias da Alpaca (mesmas chaves e mesmo SDK alpaca-py da conta).

Por que: na manha de 03/11/2026 a checagem da Fase 3 encontrou "dados da empresa
indisponiveis" em 6 das 7 acoes; com uma so fonte, uma falha do Yahoo deixa os agentes
sem as noticias da empresa.

Como entra no TradingAgents: `registrar(config)` acrescenta o fornecedor "yfinance_alpaca"
na tabela oficial de fornecedores (router.VENDOR_METHODS) e aponta a ferramenta get_news
para ele (config["tool_vendors"], recurso oficial). Assim, TODOS que pedem as noticias da
empresa recebem as duas fontes juntas, sem mudar nenhum agente:
  - noite: o Analista de Noticias (ferramenta get_news) e o Analista de Sentimento;
  - manha: a checagem rapida (checagem.buscar_noticias usa a mesma rota oficial).
As noticias GLOBAIS (get_global_news) continuam so no Yahoo, como no oficial.

Limites (para nao pesar nos tokens do Gemini):
  - Benzinga: no maximo LIMITE_ALPACA noticias por pedido (as mais novas da janela), so
    manchete e resumo (resumo cortado em LIMITE_RESUMO caracteres), sem o texto completo;
  - fora: noticias marcadas com mais de MAX_SIMBOLOS acoes (listas do tipo "maiores altas
    do dia") e as que o Yahoo ja trouxe com a mesma manchete.
Mesma janela de datas do oficial (date_window.in_window): nada depois da data da analise.

Falhas: se UMA fonte falhar, as outras noticias seguem com um aviso de que aquela fonte
esta indisponivel ("dado faltando", nao "ausencia de noticia"); se AS DUAS falharem, o
roteador oficial devolve o mesmo aviso DATA_UNAVAILABLE de antes. Cada pedido aparece no
log da fase (uma linha "[noticias] ...") e fica registrado para o JSON de auditoria.
"""
import html
import os
import re
import threading
from datetime import datetime, timedelta, timezone

VERSAO = "N1"
NOME_FORNECEDOR = "yfinance_alpaca"
LIMITE_ALPACA = 15        # noticias da Benzinga por pedido
LIMITE_RESUMO = 300       # caracteres do resumo de cada noticia
MAX_SIMBOLOS = 10         # noticia marcada com mais acoes que isso = lista generica
PEDIR_ALPACA = 50         # quantas pedir a API antes dos filtros (1 pagina)
TEMPO_LIMITE = 20         # segundos por pedido HTTP a Alpaca

_registro = []
_trava = threading.Lock()
_cliente = {}


# ------------------------------------------------------------------ registro (auditoria)
def _registrar(item):
    with _trava:
        _registro.append(item)


def consumir(ativo):
    """Devolve (e apaga) o que foi registrado para `ativo` desde a ultima vez."""
    with _trava:
        meus = [x for x in _registro if x.get("ativo") == ativo]
        _registro[:] = [x for x in _registro if x.get("ativo") != ativo]
    return meus


def descricao(fonte):
    """Texto curto de uma fonte: '12 noticias', 'nenhuma na janela', 'INDISPONIVEL (...)'."""
    status = fonte.get("status")
    if status == "ok":
        n = fonte.get("artigos", 0)
        return f"{n} noticia{'s' if n != 1 else ''}"
    if status == "sem_artigos":
        return "nenhuma na janela"
    return f"INDISPONIVEL ({fonte.get('detalhe', '')[:120]})"


def linha_log(item):
    return (f"   [noticias] {item['ativo']} {item['inicio']}..{item['fim']}: "
            f"Yahoo {descricao(item['yahoo'])} | Alpaca/Benzinga {descricao(item['alpaca'])}")


def resumo(itens):
    """Para o JSON: versao + cada pedido (fontes e contagens)."""
    return {"versao": VERSAO, "fornecedor": NOME_FORNECEDOR, "limite_alpaca": LIMITE_ALPACA,
            "pedidos": itens}


# ------------------------------------------------------------------ Alpaca (Benzinga)
def _esconder(texto):
    try:
        from comum import esconder_chaves
        return esconder_chaves(texto)
    except Exception:  # noqa: BLE001
        return str(texto)


def _cliente_padrao():
    """NewsClient oficial do alpaca-py, com as chaves do .env e limite de tempo por pedido."""
    if "c" in _cliente:
        return _cliente["c"]
    from alpaca.data.historical.news import NewsClient
    chave = (os.getenv("ALPACA_API_KEY") or "").strip()
    segredo = (os.getenv("ALPACA_SECRET_KEY") or "").strip()
    if not chave or not segredo:
        raise RuntimeError("ALPACA_API_KEY/ALPACA_SECRET_KEY ausentes no .env")
    cliente = NewsClient(chave, segredo, raw_data=True)
    sessao = getattr(cliente, "_session", None)
    if sessao is not None:
        pedir = sessao.request

        def com_limite(*args, **kwargs):
            kwargs.setdefault("timeout", TEMPO_LIMITE)
            return pedir(*args, **kwargs)
        sessao.request = com_limite
    _cliente["c"] = cliente
    return cliente


def _data_utc(texto):
    if not texto:
        return None
    if isinstance(texto, datetime):
        return texto if texto.tzinfo else texto.replace(tzinfo=timezone.utc)
    try:
        quando = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None
    return quando if quando.tzinfo else quando.replace(tzinfo=timezone.utc)


def _limpar(texto):
    """Texto simples: sem tags HTML nem entidades (&amp;), espacos normalizados."""
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(str(texto or ""))).split())


def _na_janela(quando, inicio, fim):
    try:
        from tradingagents.dataflows.date_window import in_window
        return in_window(quando, inicio, fim)
    except ImportError:   # mesma regra do oficial: [inicio, fim + 1 dia)
        if quando is None:
            return False
        return (inicio.replace(tzinfo=timezone.utc) <= quando
                < fim.replace(tzinfo=timezone.utc) + timedelta(days=1))


def artigos_alpaca(ativo, start_date, end_date, cliente=None, agora=None):
    """
    Noticias da Benzinga sobre `ativo` publicadas na janela [start_date, end_date] (datas
    AAAA-MM-DD, mesma regra do oficial). Mais novas primeiro, ja filtradas e limitadas.
    Levanta excecao se a API nao responder (quem chama decide o que fazer).
    """
    from alpaca.data.requests import NewsRequest
    cliente = cliente or _cliente_padrao()
    inicio = datetime.strptime(start_date, "%Y-%m-%d")
    fim = datetime.strptime(end_date, "%Y-%m-%d")
    agora = agora or datetime.now(timezone.utc)
    ate = min(fim.replace(tzinfo=timezone.utc) + timedelta(days=1) - timedelta(seconds=1), agora)
    de = inicio.replace(tzinfo=timezone.utc)
    if ate < de:
        return []
    resposta = cliente.get_news(NewsRequest(
        symbols=ativo, start=de, end=ate, sort="desc", limit=PEDIR_ALPACA,
        include_content=False))
    brutos = resposta.get("news", []) if isinstance(resposta, dict) else \
        [getattr(n, "model_dump", lambda: n)() for n in getattr(resposta, "data", {}).get("news", [])]
    artigos = []
    for b in brutos:
        simbolos = [str(s).upper() for s in (b.get("symbols") or [])]
        if simbolos and ativo.upper() not in simbolos:
            continue
        if len(simbolos) > MAX_SIMBOLOS:
            continue
        quando = _data_utc(b.get("created_at"))
        if quando is None or not _na_janela(quando, inicio, fim):
            continue
        titulo = _limpar(b.get("headline"))
        if not titulo:
            continue
        resumo_txt = _limpar(b.get("summary"))
        if len(resumo_txt) > LIMITE_RESUMO:
            resumo_txt = resumo_txt[:LIMITE_RESUMO].rsplit(" ", 1)[0] + "..."
        artigos.append({"titulo": titulo, "resumo": resumo_txt, "quando": quando,
                        "fonte": str(b.get("source") or "benzinga")})
    artigos.sort(key=lambda a: a["quando"], reverse=True)
    return artigos


def _normalizar(titulo):
    return " ".join("".join(c for c in titulo.lower() if c.isalnum() or c.isspace()).split())


def titulos_do_texto(texto):
    """Manchetes de um bloco no formato oficial ('### manchete (source: X)')."""
    titulos = set()
    for linha in (texto or "").splitlines():
        if linha.startswith("### "):
            t = linha[4:]
            corte = t.rfind(" (source:")
            titulos.add(_normalizar(t[:corte] if corte > 0 else t))
    return titulos


def formatar_alpaca(artigos):
    saida = []
    for a in artigos:
        quando = a["quando"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        saida.append(f"### {a['titulo']} (source: Benzinga, {quando})")
        if a["resumo"]:
            saida.append(a["resumo"])
        saida.append("")
    return "\n".join(saida).strip()


# ------------------------------------------------------------------ fornecedor combinado
def _yahoo_oficial():
    """A funcao do Yahoo lida NA HORA da tabela oficial (assim testes podem trocar)."""
    from tradingagents.dataflows import router
    metodos = router.VENDOR_METHODS["get_news"]
    funcao = metodos.get("yfinance")
    return funcao[0] if isinstance(funcao, list) else funcao


def _classificar_yahoo(texto):
    t = (texto or "").strip()
    if not t:
        return {"status": "sem_artigos", "artigos": 0}
    if t.startswith("<"):
        return {"status": "indisponivel", "artigos": 0, "detalhe": t[1:160].rstrip(">")}
    if t.lower().startswith("no news found"):
        return {"status": "sem_artigos", "artigos": 0}
    n = sum(1 for linha in t.splitlines() if linha.startswith("### "))
    return {"status": "ok" if n else "sem_artigos", "artigos": n}


def _erro_curto(erro):
    return _esconder(f"{type(erro).__name__}: {' '.join(str(erro).split())}")[:200]


def noticias_combinadas(ticker, start_date, end_date, yahoo=None, cliente=None, agora=None,
                        mostrar=True):
    """
    O fornecedor "yfinance_alpaca": noticias de `ticker` do Yahoo (oficial) + Benzinga
    (Alpaca), no formato de texto que os agentes ja recebiam. So levanta
    VendorUnavailableError se as DUAS fontes falharem (o roteador oficial transforma isso
    no aviso DATA_UNAVAILABLE, como antes).
    """
    yahoo = yahoo or _yahoo_oficial()
    item = {"ativo": ticker, "inicio": start_date, "fim": end_date,
            "quando": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    # 1. Yahoo (oficial)
    try:
        texto_y = str(yahoo(ticker, start_date, end_date) or "").strip()
        item["yahoo"] = _classificar_yahoo(texto_y)
    except Exception as erro:  # noqa: BLE001  (VendorUnavailableError ou outra falha)
        texto_y = ""
        item["yahoo"] = {"status": "indisponivel", "artigos": 0, "detalhe": _erro_curto(erro)}

    # 2. Benzinga pela Alpaca
    repetidas = 0
    try:
        artigos = artigos_alpaca(ticker, start_date, end_date, cliente=cliente, agora=agora)
        ja_vistas = titulos_do_texto(texto_y)
        novas = [a for a in artigos if _normalizar(a["titulo"]) not in ja_vistas]
        repetidas = len(artigos) - len(novas)
        novas = novas[:LIMITE_ALPACA]
        item["alpaca"] = {"status": "ok" if novas else "sem_artigos", "artigos": len(novas),
                          "repetidas_do_yahoo": repetidas}
    except Exception as erro:  # noqa: BLE001
        novas = []
        item["alpaca"] = {"status": "indisponivel", "artigos": 0, "detalhe": _erro_curto(erro)}

    _registrar(item)
    if mostrar:
        try:
            print(linha_log(item), flush=True)
        except Exception:  # noqa: BLE001
            pass

    falhou_y = item["yahoo"]["status"] == "indisponivel" and not texto_y
    falhou_a = item["alpaca"]["status"] == "indisponivel"
    if falhou_y and falhou_a:
        from tradingagents.dataflows.errors import VendorUnavailableError
        raise VendorUnavailableError(
            f"Yahoo Finance: {item['yahoo'].get('detalhe', '')}; "
            f"Benzinga via Alpaca: {item['alpaca'].get('detalhe', '')}")

    partes = [f"News about {ticker} from {start_date} to {end_date}, from two sources: "
              "Yahoo Finance and Benzinga (via the Alpaca news API).", ""]
    partes.append("[Source 1 of 2: Yahoo Finance]")
    if falhou_y:
        partes.append(f"Yahoo Finance news is unavailable right now "
                      f"({item['yahoo'].get('detalhe', '')}). This is missing data, not an "
                      "absence of news.")
    else:
        partes.append(texto_y or f"No Yahoo Finance articles about {ticker} in this window.")
    partes.append("")
    if falhou_a:
        partes.append("[Source 2 of 2: Benzinga via Alpaca]")
        partes.append(f"Benzinga news is unavailable right now "
                      f"({item['alpaca'].get('detalhe', '')}). This is missing data, not an "
                      "absence of news.")
    elif novas:
        extra = (f"; {repetidas} article(s) already listed by Yahoo omitted" if repetidas else "")
        partes.append(f"[Source 2 of 2: Benzinga via Alpaca - {len(novas)} newest article(s) "
                      f"tagged {ticker} in this window, headline and summary only{extra}]")
        partes.append(formatar_alpaca(novas))
    else:
        extra = (f" other than the {repetidas} already listed by Yahoo" if repetidas else "")
        partes.append("[Source 2 of 2: Benzinga via Alpaca]")
        partes.append(f"No Benzinga articles tagged {ticker} in this window{extra}.")
    return "\n".join(partes).strip()


# ------------------------------------------------------------------ ligar no TradingAgents
def registrar(config):
    """
    Acrescenta o fornecedor combinado na tabela oficial e aponta get_news para ele.
    Devolve o proprio `config` (ja com tool_vendors["get_news"] = "yfinance_alpaca").
    """
    from tradingagents.dataflows import router
    router.VENDOR_METHODS["get_news"][NOME_FORNECEDOR] = noticias_combinadas
    ferramentas = dict(config.get("tool_vendors") or {})
    ferramentas["get_news"] = NOME_FORNECEDOR
    config["tool_vendors"] = ferramentas
    return config

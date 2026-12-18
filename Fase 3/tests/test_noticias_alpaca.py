"""Testes offline de noticias_alpaca.py (Yahoo + Benzinga pela Alpaca). Sem rede: a API da
Alpaca e o Yahoo sao de mentira; o roteador e as ferramentas sao os OFICIAIS do TradingAgents."""
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

import noticias_alpaca as na  # noqa: E402

AGORA = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)


def artigo(titulo, quando, simbolos=("AAPL",), resumo="Resumo curto.", fonte="benzinga"):
    return {"id": hash(titulo), "headline": titulo, "summary": resumo, "source": fonte,
            "created_at": quando, "updated_at": quando, "symbols": list(simbolos),
            "author": "x", "content": "", "url": "https://exemplo"}


class ClienteFalso:
    def __init__(self, noticias=None, erro=None):
        self.noticias, self.erro, self.pedidos = noticias or [], erro, []

    def get_news(self, pedido):
        self.pedidos.append(pedido)
        if self.erro:
            raise self.erro
        return {"news": list(self.noticias)}


def yahoo_com(*titulos):
    def yahoo(ticker, inicio, fim):
        corpo = "".join(f"### {t} (source: Reuters)\nresumo {t}\nLink: https://y\n\n"
                        for t in titulos)
        return f"## {ticker} News, from {inicio} to {fim}:\n\n{corpo}"
    return yahoo


def yahoo_quebrado(ticker, inicio, fim):
    from tradingagents.dataflows.errors import VendorUnavailableError
    raise VendorUnavailableError(f"Yahoo Finance returned no news response for {ticker}")


@pytest.fixture(autouse=True)
def registro_limpo(monkeypatch):
    monkeypatch.setattr(na, "_registro", [])
    monkeypatch.setattr(na, "_cliente", {})


# ------------------------------------------------------------------ artigos_alpaca
def test_pedido_a_api_e_filtros():
    cli = ClienteFalso([
        artigo("Mais nova", "2026-11-03T10:00:00Z"),
        artigo("Lista de maiores altas", "2026-11-03T09:00:00Z",
               simbolos=[f"T{i}" for i in range(11)] + ["AAPL"]),
        artigo("Outra empresa", "2026-11-03T08:00:00Z", simbolos=("MSFT",)),
        artigo("Antiga", "2026-11-01T23:59:00Z"),
        artigo("Do meio", "2026-11-02T15:30:00Z", resumo="palavra " * 100),
        artigo("Sem data", None),
        artigo("   ", "2026-11-02T15:00:00Z"),
    ])
    lista = na.artigos_alpaca("AAPL", "2026-11-02", "2026-11-03", cliente=cli, agora=AGORA)
    assert [a["titulo"] for a in lista] == ["Mais nova", "Do meio"]
    assert len(lista[1]["resumo"]) <= na.LIMITE_RESUMO + 3 and lista[1]["resumo"].endswith("...")
    pedido = cli.pedidos[0].to_request_fields()
    assert pedido["symbols"] == "AAPL" and pedido["sort"] == "desc"
    assert pedido["limit"] == na.PEDIR_ALPACA and pedido["include_content"] is False
    assert pedido["start"].startswith("2026-11-02T00:00:00")
    assert pedido["end"].startswith("2026-11-03T12:00:00")          # nunca depois de agora


def test_janela_historica_termina_no_fim_do_dia():
    cli = ClienteFalso([artigo("No dia", "2026-10-30T23:59:59Z"),
                        artigo("Dia seguinte", "2026-10-31T00:00:00Z")])
    lista = na.artigos_alpaca("AAPL", "2026-10-28", "2026-10-30", cliente=cli, agora=AGORA)
    assert [a["titulo"] for a in lista] == ["No dia"]
    assert cli.pedidos[0].to_request_fields()["end"].startswith("2026-10-30T23:59:59")


def test_sem_chaves_levanta_erro(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        na.artigos_alpaca("AAPL", "2026-11-02", "2026-11-03", agora=AGORA)


def test_cliente_oficial_com_limite_de_tempo(monkeypatch):
    import requests
    vistos = {}

    class Parou(Exception):
        pass

    def pedir(self, metodo, url, **kwargs):
        vistos.update(kwargs, url=url)
        raise Parou()

    monkeypatch.setattr(requests.Session, "request", pedir)
    monkeypatch.setenv("ALPACA_API_KEY", "PKchavealpacafalsa")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "segredoalpacafalso")
    with pytest.raises(Parou):
        na.artigos_alpaca("AAPL", "2026-11-02", "2026-11-03", agora=AGORA)
    assert vistos["timeout"] == na.TEMPO_LIMITE and "/v1beta1/news" in vistos["url"]
    assert na._cliente_padrao() is na._cliente_padrao()                 # criado uma vez so


# ------------------------------------------------------------------ fornecedor combinado
def test_duas_fontes_juntas_sem_repetir_manchete(capsys):
    cli = ClienteFalso([artigo("Manchete igual!", "2026-11-03T10:00:00Z"),
                        artigo("So na Benzinga", "2026-11-03T09:15:00Z")])
    texto = na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03",
                                   yahoo=yahoo_com("Manchete igual", "So no Yahoo"),
                                   cliente=cli, agora=AGORA)
    assert "[Source 1 of 2: Yahoo Finance]" in texto and "### So no Yahoo (source: Reuters)" in texto
    assert "### So na Benzinga (source: Benzinga, 2026-11-03 09:15 UTC)" in texto
    assert texto.count("### Manchete igual") == 1 and "1 article(s) already listed by Yahoo" in texto
    item = na.consumir("AAPL")[0]
    assert item["yahoo"] == {"status": "ok", "artigos": 2}
    assert item["alpaca"] == {"status": "ok", "artigos": 1, "repetidas_do_yahoo": 1}
    assert na.consumir("AAPL") == []                                     # consumir apaga
    tela = capsys.readouterr().out
    assert "[noticias] AAPL 2026-11-02..2026-11-03: Yahoo 2 noticias | Alpaca/Benzinga 1 noticia" in tela


def test_limite_de_noticias_da_benzinga():
    cli = ClienteFalso([artigo(f"Noticia {i}", f"2026-11-03T{i % 10:02d}:{i:02d}:00Z")
                        for i in range(40)])
    texto = na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03", yahoo=yahoo_com(),
                                   cliente=cli, agora=AGORA, mostrar=False)
    assert texto.count("(source: Benzinga,") == na.LIMITE_ALPACA
    assert na.consumir("AAPL")[0]["alpaca"]["artigos"] == na.LIMITE_ALPACA


def test_yahoo_fora_do_ar_a_benzinga_cobre():
    cli = ClienteFalso([artigo("Fato novo", "2026-11-03T07:00:00Z", simbolos=("TSLA", "SPCX"))])
    texto = na.noticias_combinadas("TSLA", "2026-11-02", "2026-11-03", yahoo=yahoo_quebrado,
                                   cliente=cli, agora=AGORA, mostrar=False)
    assert "Yahoo Finance news is unavailable right now" in texto and "missing data" in texto
    assert "### Fato novo (source: Benzinga" in texto
    item = na.consumir("TSLA")[0]
    assert item["yahoo"]["status"] == "indisponivel" and "no news response" in item["yahoo"]["detalhe"]
    assert item["alpaca"]["status"] == "ok"


def test_alpaca_fora_do_ar_o_yahoo_segue(monkeypatch):
    monkeypatch.setenv("ALPACA_SECRET_KEY", "segredoalpacafalso")
    erro = RuntimeError("403 forbidden segredoalpacafalso")
    texto = na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03", yahoo=yahoo_com("Uma"),
                                   cliente=ClienteFalso(erro=erro), agora=AGORA, mostrar=False)
    assert "### Uma (source: Reuters)" in texto
    assert "Benzinga news is unavailable right now" in texto
    item = na.consumir("AAPL")[0]
    assert item["alpaca"]["status"] == "indisponivel"
    assert "403" in item["alpaca"]["detalhe"] and "segredoalpacafalso" not in item["alpaca"]["detalhe"]
    assert "INDISPONIVEL (RuntimeError: 403" in na.linha_log(item)


def test_nenhuma_noticia_nas_duas_fontes_nao_e_falha():
    def yahoo_vazio(ticker, inicio, fim):
        return f"No news found for {ticker} between {inicio} and {fim}"
    texto = na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03", yahoo=yahoo_vazio,
                                   cliente=ClienteFalso([]), agora=AGORA, mostrar=False)
    assert "No news found for AAPL" in texto and "No Benzinga articles tagged AAPL" in texto
    item = na.consumir("AAPL")[0]
    assert item["yahoo"]["status"] == "sem_artigos" and item["alpaca"]["status"] == "sem_artigos"
    assert na.descricao(item["yahoo"]) == "nenhuma na janela"


def test_aviso_oficial_do_yahoo_e_mantido():
    def yahoo_aviso(ticker, inicio, fim):
        return (f"<Yahoo Finance news unavailable for {inicio}..{fim}: it only serves recent "
                f"items, so this is not an absence of news for {ticker}>")
    texto = na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03", yahoo=yahoo_aviso,
                                   cliente=ClienteFalso([]), agora=AGORA, mostrar=False)
    assert "<Yahoo Finance news unavailable" in texto
    assert na.consumir("AAPL")[0]["yahoo"]["status"] == "indisponivel"


def test_as_duas_fora_do_ar_viram_o_aviso_oficial(monkeypatch):
    from tradingagents.dataflows import config as cfg
    from tradingagents.dataflows import router
    from tradingagents.dataflows.errors import VendorUnavailableError
    with pytest.raises(VendorUnavailableError):
        na.noticias_combinadas("AAPL", "2026-11-02", "2026-11-03", yahoo=yahoo_quebrado,
                               cliente=ClienteFalso(erro=ConnectionError("x")), agora=AGORA,
                               mostrar=False)
    # pelo roteador oficial: o mesmo DATA_UNAVAILABLE de antes (nao derruba a analise)
    monkeypatch.setattr(cfg, "_config", copy.deepcopy(cfg._config))
    monkeypatch.setitem(router.VENDOR_METHODS["get_news"], "yfinance", yahoo_quebrado)
    monkeypatch.setattr(na, "_cliente_padrao", lambda: ClienteFalso(erro=ConnectionError("x")))
    config = na.registrar({"tool_vendors": {}})
    cfg.set_config(config)
    texto = router.route_to_vendor("get_news", "AAPL", "2026-11-02", "2026-11-03")
    assert texto.startswith("DATA_UNAVAILABLE")


# ------------------------------------------------------------------ ligado no TradingAgents
def test_registrar_aponta_a_ferramenta_oficial_para_as_duas_fontes(monkeypatch):
    from tradingagents.agents import tools
    from tradingagents.dataflows import config as cfg
    from tradingagents.dataflows import router
    monkeypatch.setattr(cfg, "_config", copy.deepcopy(cfg._config))
    monkeypatch.setitem(router.VENDOR_METHODS["get_news"], "yfinance", yahoo_com("Do Yahoo"))
    cli = ClienteFalso([artigo("Da Benzinga", "2026-11-02T20:00:00Z")])
    monkeypatch.setattr(na, "_cliente_padrao", lambda: cli)
    base = {"tool_vendors": {"get_stock_data": "yfinance"}, "outra": 1}
    config = na.registrar(base)
    assert config is base and config["tool_vendors"] == {"get_stock_data": "yfinance",
                                                         "get_news": na.NOME_FORNECEDOR}
    assert router.VENDOR_METHODS["get_news"][na.NOME_FORNECEDOR] is na.noticias_combinadas
    cfg.set_config(config)
    # a mesma chamada que o Analista de Sentimento faz (e o de Noticias, pela ferramenta)
    texto = tools.get_news.func("AAPL", "2026-10-27", "2026-11-02")
    assert "### Do Yahoo (source: Reuters)" in texto and "### Da Benzinga (source: Benzinga" in texto
    # noticias globais continuam so no Yahoo (oficial)
    assert router.get_vendor("news_data", "get_global_news") == "yfinance"
    assert na.consumir("AAPL")[0]["fim"] == "2026-11-02"


def test_resumo_para_o_json():
    r = na.resumo([{"ativo": "AAPL"}])
    assert r == {"versao": na.VERSAO, "fornecedor": "yfinance_alpaca",
                 "limite_alpaca": na.LIMITE_ALPACA, "pedidos": [{"ativo": "AAPL"}]}


def test_titulos_do_texto():
    assert na.titulos_do_texto("### Apple sobe 3% (source: X)\nresumo\n### Sem fonte\n") == {
        "apple sobe 3", "sem fonte"}


def test_consumir_separa_por_acao():
    for ativo in ("AAPL", "MSFT", "AAPL"):
        na.noticias_combinadas(ativo, "2026-11-02", "2026-11-03", yahoo=yahoo_com("x"),
                               cliente=ClienteFalso([]), agora=AGORA, mostrar=False)
    assert [x["ativo"] for x in na.consumir("AAPL")] == ["AAPL", "AAPL"]
    assert [x["ativo"] for x in na.consumir("MSFT")] == ["MSFT"]
    assert na.consumir("AAPL") == [] and na.consumir("MSFT") == []


def test_texto_limpo_e_data_sem_fuso():
    cli = ClienteFalso([artigo("Apple &amp; Google <b>sobem</b>", "2026-11-03T10:00:00",
                               resumo="<p>Primeira&nbsp;frase.</p>"),
                        artigo("Outra", "2026-11-03T11:00:00Z")])
    lista = na.artigos_alpaca("AAPL", "2026-11-02", "2026-11-03", cliente=cli, agora=AGORA)
    assert [a["titulo"] for a in lista] == ["Outra", "Apple & Google sobem"]
    assert lista[1]["resumo"] == "Primeira\xa0frase." or lista[1]["resumo"] == "Primeira frase."
    assert all(a["quando"].tzinfo is not None for a in lista)

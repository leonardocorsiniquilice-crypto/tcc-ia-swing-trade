"""Testes offline de checagem.py (checagem rapida da manha). Modelo e noticias de mentira."""
import sys
from pathlib import Path

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from checagem import (  # noqa: E402
    LIMITE_EMPRESA,
    LIMITE_TEXTO,
    ChecagemManha,
    buscar_noticias,
    checar,
    criar_chamador_checagem,
    montar_mensagens,
    variacao_percentual,
)

NOITE = {"data_analise": "2026-10-26",
         "resumo": {"nota": "Buy", "acao_trader": "Buy", "stop": 184.0, "alvo": None,
                    "prazo": "3-6 meses"},
         "niveis": {"alvo": 230.0, "alvo_fonte": "pedido_extra"},
         "relatorios": {"final_trade_decision": "DECISAO-DA-NOITE"}}


def resp(valor, motivo="m"):
    return lambda mensagens: ChecagemManha(fato_relevante=valor, motivo=motivo)


def test_variacao():
    assert variacao_percentual(200.0, 210.0) == pytest.approx(5.0)
    assert variacao_percentual(None, 210.0) is None and variacao_percentual(200.0, None) is None
    assert variacao_percentual(0, 1) is None


def test_mensagem_leva_decisao_niveis_noticias_e_preco():
    m = montar_mensagens("AAPL", NOITE, "NOTICIAS-X", 200.0, 204.0, "09:15 NY")
    u = m[1]["content"]
    for trecho in ("AAPL", "2026-10-26", "Buy", "184.0", "230.0", "DECISAO-DA-NOITE",
                   "NOTICIAS-X", "+2.00%", "09:15 NY", "Brazilian Portuguese"):
        assert trecho in u
    assert "Do not call external tools" in m[0]["content"]
    assert "Latest traded price: unavailable" in montar_mensagens(
        "AAPL", NOITE, "", None, None, "")[1]["content"]


@pytest.mark.parametrize("valor", [True, False])
def test_resposta_do_modelo_vale(valor):
    r = checar("AAPL", NOITE, "n", 200.0, 201.0, "", resp(valor, "  texto  com   espacos "))
    assert r["relevante"] is valor and r["motivo"] == "texto com espacos" and not r["gatilho"]


@pytest.mark.parametrize("chamar", [lambda m: None, lambda m: (_ for _ in ()).throw(RuntimeError("x"))])
def test_falha_vira_none(chamar):
    r = checar("AAPL", NOITE, "n", 200.0, 201.0, "", chamar)
    assert r["relevante"] is None and r["motivo"]


def test_gatilho_de_variacao_forca_reanalise():
    r = checar("AAPL", NOITE, "n", 200.0, 191.0, "", resp(False), gatilho_variacao=4.0)
    assert r["relevante"] is True and r["gatilho"] and "-4.50%" in r["motivo"]
    r = checar("AAPL", NOITE, "n", 200.0, 193.0, "", resp(False), gatilho_variacao=4.0)
    assert r["relevante"] is False and not r["gatilho"]
    r = checar("AAPL", NOITE, "n", 200.0, 150.0, "", resp(False), gatilho_variacao=0)
    assert r["relevante"] is False


def test_buscar_noticias_usa_as_rotas_oficiais_e_tolera_falha():
    pedidos = []

    def rota(metodo, *args):
        pedidos.append((metodo, args))
        if metodo == "get_global_news":
            raise ConnectionError("x")
        return "materia " * 5000

    texto = buscar_noticias("AAPL", "2026-10-26", "2026-10-27", rota=rota)
    assert pedidos[0] == ("get_news", ("AAPL", "2026-10-26", "2026-10-27"))
    assert pedidos[1][0] == "get_global_news"
    assert "(source unavailable: ConnectionError)" in texto
    # noticias da empresa limitadas (duas fontes desde 03/11/2026: limite maior)
    assert LIMITE_EMPRESA - 10 < texto.count("materia") * len("materia ") <= LIMITE_EMPRESA + 8
    assert len(texto) < LIMITE_EMPRESA + 500


def test_buscar_noticias_limita_as_globais_a_parte():
    def rota(metodo, *args):
        return ("global " if metodo == "get_global_news" else "empresa ") * 5000

    texto = buscar_noticias("AAPL", "2026-10-26", "2026-10-27", rota=rota)
    empresa, globais = texto.split("Global/macro news")
    assert len(globais) < LIMITE_TEXTO + 100 and len(empresa) > LIMITE_EMPRESA - 100


def test_chamador_usa_a_tecnica_oficial(monkeypatch):
    oficial = pytest.importorskip("tradingagents.agents.structured")
    vistos = {"n": 0}
    monkeypatch.setattr(oficial, "bind_structured", lambda llm, esq, nome: ("ok", esq))
    respostas = [None, ChecagemManha(fato_relevante=False)]

    def invoke(estruturado, prompt, nome):
        vistos["n"] += 1
        assert estruturado[1] is ChecagemManha
        return respostas.pop(0)

    monkeypatch.setattr(oficial, "invoke_structured", invoke)
    assert criar_chamador_checagem(object())([]).fato_relevante is False
    assert vistos["n"] == 2

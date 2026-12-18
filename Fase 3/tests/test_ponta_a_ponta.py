"""
Teste de PONTA A PONTA: executar_fase3.main() com o GRAFO OFICIAL do TradingAgents
(12 agentes de verdade), o painel e a simulacao DE VERDADE (statsmodels e arch).
So sao de mentira: o modelo de linguagem (registra os prompts), a Alpaca, e os precos e
balancos (dados inventados, para nao usar a rede).
"""
import csv
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("tradingagents")
pytest.importorskip("statsmodels")
pytest.importorskip("arch")
pytest.importorskip("alpaca.trading")

from test_grafo_oficial import AGENTES, DEPOIS_DO_TRADER, ModeloFalso, _quem  # noqa: E402

PASTA = Path(__file__).resolve().parent.parent
ARQUIVOS = ["executar_fase3.py", "checagem.py", "comum.py", "corretora.py", "decisao.py",
            "medidor.py", "niveis.py", "ordens.py", "registro.py", "camada.py", "painel.py",
            "simulacao.py", "confirmacao.py", "licao_semanal.py", "noticias_alpaca.py",
            "materiais/ficha_academica.md"]
MODULOS = ["checagem", "comum", "corretora", "decisao", "medidor", "niveis", "ordens",
           "registro", "camada", "painel", "simulacao", "confirmacao", "licao_semanal",
           "noticias_alpaca", "executar_fase3_pap"]


def _serie(n=800, p_final=100.0, semente=0):
    rng = np.random.default_rng(semente)
    r = rng.normal(0.0005, 0.018, n)
    fech = np.exp(np.cumsum(r))
    fech = fech / fech[-1] * p_final
    ant = np.r_[fech[0], fech[:-1]]
    return pd.DataFrame({"Date": pd.bdate_range(end="2026-10-23", periods=n),
                         "Open": ant, "High": np.maximum(ant, fech) * 1.006,
                         "Low": np.minimum(ant, fech) * 0.994, "Close": fech, "Volume": 1})


class Corretora:
    def conta(self):
        return {"numero": "PA-F3", "status": "ACTIVE", "caixa": 100000.0,
                "patrimonio": 100000.0, "bloqueada": False}

    def relogio(self):
        from datetime import datetime, timezone
        agora = datetime.now(timezone.utc)
        return {"aberto": False, "proxima_abertura": agora, "proximo_fechamento": agora}

    def dia_de_pregao(self, dia):
        return True

    def pregao_anterior(self, dia):
        return None

    def posicoes(self):
        return {}

    def ordens_abertas(self, simbolo):
        return []

    def ultimo_preco(self, simbolo):
        return 100.0

    def data_ultima_compra(self, simbolo):
        return None


@pytest.fixture
def pap(tmp_path, monkeypatch):
    for nome in ARQUIVOS:
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PASTA / nome, tmp_path / nome)
    for chave, valor in {
        "GOOGLE_API_KEY": "chave-falsa", "ALPACA_API_KEY": "PKfalsa", "ALPACA_SECRET_KEY": "s",
        "ALPACA_CONTA_ESPERADA": "PA-F3", "TRADINGAGENTS_RESULTS_DIR": str(tmp_path / "resultados"),
        "TRADINGAGENTS_CACHE_DIR": str(tmp_path / "cache"),
        "TRADINGAGENTS_MEMORY_LOG_PATH": str(tmp_path / "memoria" / "m.md"),
        "TRADINGAGENTS_NO_UPDATE_CHECK": "1", "PAUSA_ENTRE_ATIVOS": "0",
    }.items():
        monkeypatch.setenv(chave, valor)
    for nome in ("TRADE_SYMBOLS", "CONDICAO", "GEMINI_API_KEY", "TRADINGAGENTS_OUTPUT_LANGUAGE"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.syspath_prepend(str(tmp_path))
    for nome in MODULOS:
        monkeypatch.delitem(sys.modules, nome, raising=False)

    import tradingagents.agents.analysts.sentiment_analyst as sent
    import tradingagents.graph.trading_graph as tg

    modelo = ModeloFalso()
    ModeloFalso.prompts = []
    original_estruturado = ModeloFalso.with_structured_output

    def estruturado(self, schema, **kwargs):
        if schema.__name__ in ("NiveisPropostos", "ChecagemManha"):
            from langchain_core.runnables import RunnableLambda
            return RunnableLambda(lambda e: None)
        return original_estruturado(self, schema, **kwargs)
    monkeypatch.setattr(ModeloFalso, "with_structured_output", estruturado)

    class Cliente:
        def __init__(self, *a, **k):
            pass

        def get_llm(self):
            return modelo
    monkeypatch.setattr(tg, "create_tier_client", lambda *a, **k: Cliente())
    monkeypatch.setattr(tg, "resolve_instrument_identity", lambda t: {})
    monkeypatch.setattr(sent, "jev_screen", lambda t: None)
    monkeypatch.setattr(sent, "fetch_stocktwits_messages", lambda *a, **k: "(none)")
    monkeypatch.setattr(sent, "fetch_reddit_posts", lambda *a, **k: "(none)")
    monkeypatch.setattr(sent.get_news, "func", lambda *a, **k: "(none)")

    spec = importlib.util.spec_from_file_location("executar_fase3_pap",
                                                  tmp_path / "executar_fase3.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    import painel

    precos = {"NVDA": _serie(semente=1), "SPY": _serie(semente=2), "^VIX": _serie(semente=3)}
    datas = pd.date_range("2026-09-30", periods=8, freq="-3ME")
    dre = pd.DataFrame({d: {"Total Revenue": 30.0, "Gross Profit": 22.0,
                            "Operating Income": 18.0} for d in datas})
    bal = pd.DataFrame({d: {"Total Assets": 150.0} for d in datas})
    monkeypatch.setattr(painel, "carregar_precos_padrao", lambda s, d: precos[s])
    monkeypatch.setattr(painel, "carregar_balancos_padrao", lambda s: (dre, bal))
    resultado = (pd.Timestamp.today().normalize() + pd.offsets.BDay(2)).date()
    monkeypatch.setattr(painel, "carregar_calendario_padrao", lambda s: [resultado])
    monkeypatch.setattr(modulo, "carregar_precos_padrao", lambda s, d: precos[s])
    monkeypatch.setattr(modulo, "Corretora", Corretora)
    monkeypatch.setattr(modulo.time, "sleep", lambda s: None)
    return modulo, modelo, tmp_path


def test_ensaio_real_de_uma_acao_com_o_grafo_oficial(pap, capsys):
    modulo, modelo, pasta = pap
    assert modulo.main(["NVDA"]) == 0
    tela = capsys.readouterr().out
    assert "painel pronto (todas as linhas calculadas)" in tela
    assert "Simulacao      :" in tela

    # os 12 agentes receberam a camada; a simulacao so chegou depois do Trader
    vistos = {}
    for prompt in modelo.prompts:
        nome = _quem(prompt)
        if nome:
            vistos.setdefault(nome, []).append(prompt)
    assert set(vistos) == set(AGENTES)
    for nome, prompts in vistos.items():
        for p in prompts:
            assert "ACADEMIC FRAMEWORK FOR THIS TEAM" in p and "QUANTITATIVE PANEL FOR NVDA" in p
            bloco_painel = p[p.index("QUANTITATIVE PANEL FOR NVDA"):p.index("- Open position")]
            assert "Hamilton model" in bloco_painel and "unavailable" not in bloco_painel
            assert "INSIDE the 5-day holding window" in bloco_painel
            assert ("ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL" in p) == \
                (nome in DEPOIS_DO_TRADER)

    with open(pasta / "decisions_log_fase3_ensaio.csv", newline="", encoding="utf-8-sig") as f:
        linha = list(csv.DictReader(f))[0]
    assert linha["order_status"] == "ENSAIO_NAO_ENVIADA" and linha["condition"] == "C3_academico"
    assert linha["stop_loss"] == "96.0" and linha["take_profit"] == "108.0"
    assert linha["academic_version"] == "F3-v3" and linha["panel_errors"] == ""
    assert 1 <= int(linha["earnings_bdays"]) <= 5
    assert float(linha["regime_spy"]) >= 0 and float(linha["final_sim_var95"]) > 0
    assert 0 <= float(linha["trader_sim_stop_prob"]) <= 1
    assert linha["theme_tags"].startswith("A=")

    arquivo = sorted((pasta / "resultados").glob("NVDA_*.json"))[-1]
    pacote = json.loads(arquivo.read_text(encoding="utf-8"))
    cam = pacote["camada_academica"]
    assert cam["simulacao_trader"]["simulou"] and cam["simulacao_trader"]["stop"] == 96.0
    assert cam["painel"]["regime_spy"]["prob_agitado"] >= 0
    assert pacote["simulacao_final"]["alvo"] == 108.0
    # camada F3-c2: a simulacao do Trader ja tem o alvo dele (104) e, antes da compra, o
    # Gestor viu a simulacao da ORDEM EXATA (stop 96 e alvo 108 dele) e confirmou
    assert cam["simulacao_trader"]["alvo"] == 104.0
    assert cam["simulacao_trader"]["prob_alvo"] is not None
    conf = pacote["confirmacao_gestor"]
    assert conf["decisao"] == "CONFIRM" and (conf["stop"], conf["alvo"]) == (96.0, 108.0)
    pedidos = [x for x in modelo.prompts if "ACADEMIC SIMULATION OF THE EXACT ORDER" in x]
    assert len(pedidos) == 1 and "Order target 108.00" in pedidos[0]
    assert "Research Manager's investment plan" in pedidos[0]
    assert "Confirmacao    : o Gestor CONFIRMOU" in tela
    assert len(cam["temas_por_agente"]) == 12
    assert cam["temas_citados"] == {t: sum(c[t] for c in cam["temas_por_agente"].values())
                                    for t in "ABCDE"}

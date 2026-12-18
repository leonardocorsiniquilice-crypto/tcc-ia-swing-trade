"""
Testes da simulacao de Monte Carlo (simulacao.py) com dados inventados de resposta conhecida.
"""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("arch")

import simulacao  # noqa: E402


def barras(rel_open, rel_high, rel_low, rel_close, n=260, p0=100.0):
    """Historico em que TODO pregao repete as mesmas barras relativas."""
    fech = [p0]
    for _ in range(n - 1):
        fech.append(fech[-1] * rel_close)
    fech = np.array(fech)
    ant = np.r_[fech[0], fech[:-1]]
    return pd.DataFrame({"Date": pd.bdate_range("2025-01-01", periods=n),
                         "Open": ant * rel_open, "High": ant * rel_high,
                         "Low": ant * rel_low, "Close": fech})


def test_semente_fixa_repete_o_resultado():
    rng = np.random.default_rng(0)
    fech = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, 300)))
    df = pd.DataFrame({"Date": pd.bdate_range("2025-01-01", periods=300), "Open": fech,
                       "High": fech * 1.01, "Low": fech * 0.99, "Close": fech})
    a = simulacao.simular(df, stop=fech[-1] * 0.96, semente=11, caminhos=2000)
    b = simulacao.simular(df, stop=fech[-1] * 0.96, semente=11, caminhos=2000)
    assert a == b
    assert simulacao.semente_para("NVDA", "2026-10-23") == simulacao.semente_para("NVDA",
                                                                                  "2026-10-23")
    assert simulacao.semente_para("NVDA", "2026-10-23") != simulacao.semente_para("AAPL",
                                                                                  "2026-10-23")


def test_mercado_que_so_sobe_nunca_bate_o_stop():
    df = barras(1.0, 1.01, 1.0, 1.01)                     # +1% por dia, sem queda no dia
    res = simulacao.simular(df, stop=df["Close"].iloc[-1] * 0.97, caminhos=500, semente=1)
    assert res["prob_stop"] == 0
    # 5 pregoes: entra na abertura do dia 1 (= ultimo fechamento) e sai no 5o fechamento
    assert res["resultado_medio"] == pytest.approx((1.01 ** 5 - 1) * 1000)
    assert res["var95"] < 0                                  # nem os piores casos perdem


def test_stop_limita_a_perda_quando_nao_ha_gap():
    df = barras(1.0, 1.0, 0.95, 0.99)                      # cai 5% dentro do dia, fecha -1%
    p0 = df["Close"].iloc[-1]
    res = simulacao.simular(df, stop=p0 * 0.97, caminhos=500, semente=2)
    assert res["prob_stop"] == 1
    assert res["var95"] == pytest.approx(30, abs=1e-6)      # sai exatamente no stop (-3%)
    assert res["cvar95"] == pytest.approx(30, abs=1e-6)


def test_gap_abaixo_do_stop_perde_mais_que_o_stop():
    # dia 1: abre igual ao fechamento (entrada) e fecha -1%; nos dias seguintes abre -5%
    df = barras(0.95, 0.95, 0.95, 0.99)
    p0 = df["Close"].iloc[-1]
    res = simulacao.simular(df, stop=p0 * 0.97, caminhos=200, semente=3)
    # entrada na abertura do dia 1 (p0 * 0.95), que ja e abaixo do stop -> sai na hora
    assert res["prob_stop"] == 1 and res["var95"] == pytest.approx(0, abs=1e-6)

    df2 = pd.concat([barras(1.0, 1.0, 1.0, 1.0, n=200),
                     barras(0.94, 0.94, 0.94, 0.94, n=60, p0=100.0)], ignore_index=True)
    df2["Date"] = pd.bdate_range("2025-01-01", periods=len(df2))
    res2 = simulacao.simular(df2, stop=df2["Close"].iloc[-1] * 0.97, caminhos=2000, semente=4)
    assert res2["var95"] > 30                               # gap: perda maior que os 3% do stop


def test_alvo_e_stop_no_mesmo_dia_conta_o_stop():
    df = barras(1.0, 1.10, 0.90, 1.0)
    p0 = df["Close"].iloc[-1]
    res = simulacao.simular(df, stop=p0 * 0.95, alvo=p0 * 1.05, caminhos=300, semente=5)
    assert res["prob_stop"] == 1 and res["prob_alvo"] == 0


def test_alvo_atingido():
    df = barras(1.0, 1.06, 1.0, 1.0)
    p0 = df["Close"].iloc[-1]
    res = simulacao.simular(df, stop=p0 * 0.95, alvo=p0 * 1.05, caminhos=300, semente=6)
    assert res["prob_alvo"] == 1 and res["resultado_medio"] == pytest.approx(50)


def test_probabilidades_de_toque_e_faixa():
    rng = np.random.default_rng(7)
    fech = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 300)))
    df = pd.DataFrame({"Date": pd.bdate_range("2025-01-01", periods=300), "Open": fech,
                       "High": fech * 1.01, "Low": fech * 0.99, "Close": fech})
    res = simulacao.simular(df, caminhos=3000, semente=8)
    q = res["prob_queda"]
    assert 1 >= q[0.02] >= q[0.04] >= q[0.06] >= 0          # mais longe = menos provavel
    f5, f50, f95 = res["faixa"]
    assert f5 < f50 < f95
    assert res["prob_stop"] is None and res["prob_alvo"] is None


def test_historico_curto_recusa():
    df = barras(1, 1, 1, 1, n=30)
    with pytest.raises(ValueError):
        simulacao.simular(df)


def test_textos():
    df = barras(1.0, 1.02, 0.98, 1.0)
    res = simulacao.simular(df, stop=df["Close"].iloc[-1] * 0.97, caminhos=200, semente=9)
    t = simulacao.texto_proposta(res, "Buy")
    assert "ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL" in t and "Proposed stop" in t
    assert "**" not in t                       # nao confunde a leitura oficial da proposta
    assert "did not propose a buy (Hold)" in simulacao.texto_proposta(None, "Hold")
    assert "VaR95" in simulacao.texto_final(res)

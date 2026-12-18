"""
Testes do painel quantitativo (painel.py) com dados INVENTADOS de resposta conhecida.
Sem rede: os carregadores de precos e balancos sao de mentira.
"""
import math

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")

import painel  # noqa: E402


def tabela(fechamentos, inicio="2022-01-03", amplitude=0.0):
    fech = np.asarray(fechamentos, dtype=float)
    return pd.DataFrame({"Date": pd.bdate_range(inicio, periods=len(fech)),
                         "Open": fech, "High": fech * (1 + amplitude),
                         "Low": fech * (1 - amplitude), "Close": fech})


# ------------------------------------------------------------------ Tema A
def test_momentum_12_1_ignora_o_ultimo_mes():
    fech = np.linspace(100, 200, 300)
    df = tabela(fech)
    esperado = fech[-22] / fech[-253] - 1
    assert painel.momentum_12_1(df) == pytest.approx(esperado)
    assert painel.momentum_12_1(tabela(fech[:200])) is None          # historico curto


def test_distancia_da_media():
    df = tabela([10] * 49 + [20])                                    # media = 10.2
    assert painel.distancia_media(df, 50) == pytest.approx(20 / 10.2 - 1)
    assert painel.distancia_media(df, 200) is None


# ------------------------------------------------------------------ Tema B
def test_retornos_de_1_5_e_20_pregoes():
    df = tabela(np.arange(1, 31, dtype=float))                        # 1, 2, ..., 30
    assert painel.retorno(df, 1) == pytest.approx(30 / 29 - 1)
    assert painel.retorno(df, 5) == pytest.approx(30 / 25 - 1)
    assert painel.retorno(df, 20) == pytest.approx(30 / 10 - 1)
    assert painel.retorno(df, 40) is None


def test_movimento_fora_do_comum_tem_z_alto():
    rng = np.random.default_rng(0)
    fech = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    fech[-5:] = fech[-6] * np.exp(np.cumsum([0.03] * 5))             # +15% em 5 dias
    z = painel.z_movimento(tabela(fech))
    assert z > 3
    normal = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    assert abs(painel.z_movimento(tabela(normal))) < 3


# ------------------------------------------------------------------ Tema D
def test_volatilidade_anualizada():
    r = np.tile([0.01, -0.01], 100)
    fech = 100 * np.exp(np.cumsum(np.r_[0, r]))
    esperado = np.std(r[-20:], ddof=1) * math.sqrt(252)
    assert painel.volatilidade(tabela(fech), 20) == pytest.approx(esperado)


def test_atr_de_wilder_com_amplitude_constante():
    df = tabela([100.0] * 60, amplitude=0.02)                         # amplitude 4 todo dia
    assert painel.atr_percentual(df) == pytest.approx(0.04)


def test_regime_de_hamilton_acha_o_periodo_agitado():
    rng = np.random.default_rng(42)
    r = np.r_[rng.normal(0.0005, 0.01, 500), rng.normal(-0.001, 0.03, 60)]
    df = tabela(100 * np.exp(np.cumsum(np.r_[0, r])))
    reg = painel.regime_hamilton(df)
    assert reg["prob_agitado"] > 0.9                                   # terminou agitado
    assert reg["vol_agitado"] == pytest.approx(0.03 * math.sqrt(252), rel=0.25)
    assert reg["vol_calmo"] == pytest.approx(0.01 * math.sqrt(252), rel=0.25)

    calmo = np.r_[rng.normal(0, 0.03, 60), rng.normal(0, 0.01, 500)]
    reg2 = painel.regime_hamilton(tabela(100 * np.exp(np.cumsum(np.r_[0, calmo]))))
    assert reg2["prob_agitado"] < 0.1                                  # terminou calmo


def test_regime_de_hamilton_nao_para_no_otimo_local():
    # caso real visto em teste: 3 anos calmos (2%/dia) e 25 dias agitados (5%/dia) no fim.
    # Com um so ponto de partida, a statsmodels achava 1,5% e 2,4% (errado).
    rng = np.random.default_rng(2026)
    vols = np.full(1255, 0.02)
    vols[1230:] *= 2.5
    r = rng.normal(0.0008, vols)
    reg = painel.regime_hamilton(tabela(100 * np.exp(np.cumsum(np.r_[0, r]))))
    assert reg["vol_calmo"] == pytest.approx(0.02 * math.sqrt(252), rel=0.15)
    assert reg["vol_agitado"] == pytest.approx(0.041 * math.sqrt(252), rel=0.15)
    assert reg["prob_agitado"] > 0.9 and reg["duracao_agitado"] > 20


def test_texto_do_regime():
    base = {"prob_agitado": 0.3, "vol_agitado": 0.5, "vol_calmo": 0.2}
    assert "typically lasting about 25 trading days" in painel._regime_txt(
        dict(base, duracao_agitado=25.0))
    assert "weak signal" in painel._regime_txt(dict(base, duracao_agitado=1.3))
    assert painel._regime_txt(None) == "unavailable"


def test_vix_e_percentil():
    v = painel.nivel_vix(tabela(list(range(10, 30)) + [15]))
    assert v["vix"] == 15 and v["percentil"] == pytest.approx(5 / 20)


def test_correlacao_entre_acoes():
    rng = np.random.default_rng(3)
    base = rng.normal(0, 0.01, 300)
    a = tabela(100 * np.exp(np.cumsum(base)))
    b = tabela(50 * np.exp(np.cumsum(base)))                           # mesmos retornos
    c = tabela(50 * np.exp(np.cumsum(rng.normal(0, 0.01, 300))))       # independente
    assert painel.correlacao(a, b) == pytest.approx(1.0, abs=1e-6)
    assert abs(painel.correlacao(a, c)) < 0.2


# ------------------------------------------------------------------ Tema C
def balancos(trimestres=8):
    datas = pd.date_range("2024-12-31", periods=trimestres, freq="-3ME")
    dre = pd.DataFrame({d: {"Total Revenue": 100.0, "Gross Profit": 60.0,
                            "Operating Income": 30.0 if i < 4 else 20.0}
                        for i, d in enumerate(datas)})
    bal = pd.DataFrame({d: {"Total Assets": 1000.0 if i == 0 else 900.0}
                        for i, d in enumerate(datas)})
    return dre, bal


def test_lucratividade_dos_ultimos_4_trimestres():
    dre, bal = balancos()
    res = painel.lucratividade(dre, bal)
    assert res["bruta_ativos"] == pytest.approx(240 / 1000)           # 4 x 60 / ativo atual
    assert res["margem_op"] == pytest.approx(0.30)
    assert res["margem_tri"] == pytest.approx(0.30)
    assert res["margem_tri_ano_ant"] == pytest.approx(0.20)           # 31/12/2023
    assert res["trimestre"] == "2024-12-31" and res["faltando"] == []


def test_lucratividade_com_5_trimestres_como_o_yahoo_costuma_dar():
    dre, bal = balancos(5)
    res = painel.lucratividade(dre, bal)
    assert res["margem_op"] == pytest.approx(0.30) and res["faltando"] == []
    assert res["margem_tri_ano_ant"] == pytest.approx(0.20)


def test_lucratividade_pula_coluna_vazia_do_yahoo():
    # o Yahoo as vezes traz uma coluna (data) sem valores: ela nao pode zerar a linha
    dre, bal = balancos(6)
    dre.loc[:, dre.columns[0]] = np.nan
    res = painel.lucratividade(dre, bal)
    assert res["trimestre"] == "2024-09-30"
    assert res["margem_op"] == pytest.approx(0.275)                   # 30, 30, 30, 20
    assert res["bruta_ativos"] == pytest.approx(240 / 1000)
    assert res["margem_tri_ano_ant"] == pytest.approx(0.20)
    bal.loc[:, bal.columns[0]] = np.nan                               # ativo mais recente vazio
    assert painel.lucratividade(dre, bal)["bruta_ativos"] == pytest.approx(240 / 900)


def test_lucratividade_nao_junta_trimestres_com_buraco():
    dre, bal = balancos(6)
    dre.loc[:, dre.columns[2]] = np.nan                               # falta um no meio
    res = painel.lucratividade(dre, bal)
    assert res["margem_op"] is None and res["bruta_ativos"] is None
    assert res["margem_tri"] == pytest.approx(0.30)
    assert any("seguidos" in f for f in res["faltando"])


def test_lucratividade_com_poucos_trimestres_ou_sem_tabela():
    dre, bal = balancos(4)
    res = painel.lucratividade(dre, bal)
    assert res["margem_op"] == pytest.approx(0.30) and res["margem_tri_ano_ant"] is None
    assert res["faltando"] == ["margem: sem o mesmo trimestre um ano antes"]
    vazio = painel.lucratividade(None, bal)
    assert vazio["margem_op"] is None and vazio["faltando"]
    sem_bruto = painel.lucratividade(dre.drop(index="Gross Profit"), bal)
    assert sem_bruto["bruta_ativos"] is None and "sem a conta Gross Profit" in sem_bruto["faltando"]


# ------------------------------------------------------------------ resultado trimestral
def test_proximo_resultado_em_dias_uteis():
    import datetime as dt
    hoje = "2026-10-26"                                               # segunda-feira
    assert painel.proximo_resultado([dt.date(2026, 10, 28)], hoje) == {
        "data": "2026-10-28", "data_fim": None, "passou": False, "dias_uteis": 2}
    assert painel.proximo_resultado([dt.date(2026, 10, 26)], hoje)["dias_uteis"] == 0
    assert painel.proximo_resultado([dt.date(2026, 11, 2)], hoje)["dias_uteis"] == 5
    assert painel.proximo_resultado([dt.date(2026, 11, 19)], hoje)["dias_uteis"] == 18
    faixa = painel.proximo_resultado([dt.date(2026, 11, 3), dt.date(2026, 10, 29)], hoje)
    assert faixa["data"] == "2026-10-29" and faixa["data_fim"] == "2026-11-03"
    assert painel.proximo_resultado([dt.date(2026, 10, 22)], hoje)["passou"] is True
    assert painel.proximo_resultado([], hoje) is None


def test_texto_do_resultado_dentro_e_fora_da_janela():
    texto = painel._resultado_txt
    dentro = texto({"data": "2026-10-28", "data_fim": None, "passou": False, "dias_uteis": 2})
    assert "INSIDE the 5-day holding window" in dentro and "understate" in dentro
    fora = texto({"data": "2026-11-19", "data_fim": None, "passou": False, "dias_uteis": 18})
    assert "after the 5-day holding window" in fora and "INSIDE" not in fora
    assert "today" in texto({"data": "2026-10-26", "data_fim": None, "passou": False,
                             "dias_uteis": 0})
    assert "not published yet" in texto({"data": "2026-10-22", "data_fim": None,
                                         "passou": True, "dias_uteis": None})
    assert texto(None) == "unavailable"


# ------------------------------------------------------------------ Tema E
def test_pregoes_desde_a_compra_conta_o_dia_da_compra():
    df = tabela(range(1, 11), inicio="2026-10-12")                    # 12/10 a 23/10
    assert painel.pregoes_desde(df, "2026-10-23") == 1
    assert painel.pregoes_desde(df, "2026-10-19") == 5
    assert painel.pregoes_desde(df, None) is None


# ------------------------------------------------------------------ painel inteiro
def carregador(precos):
    def carregar(simbolo, data):
        if simbolo not in precos:
            raise ConnectionError(f"sem dados de {simbolo}")
        return precos[simbolo]
    return carregar


def test_painel_completo_e_texto():
    rng = np.random.default_rng(5)
    precos = {s: tabela(100 * np.exp(np.cumsum(rng.normal(0, 0.012, 400))), amplitude=0.01)
              for s in ("NVDA", "SPY", "^VIX", "AAPL")}
    p = painel.calcular_painel(
        "NVDA", "2026-10-23",
        posicoes={"NVDA": {"qty": 5, "preco_medio": 90.0}, "AAPL": {"qty": 3, "preco_medio": 1}},
        datas_compra={"NVDA": str(precos["NVDA"]["Date"].iloc[-6].date())},
        carregar_precos=carregador(precos), carregar_balancos=lambda s: balancos(),
        carregar_calendario=lambda s: [pd.Timestamp("2026-10-28")],
        simular_risco=lambda df: {"caminhos": 10000, "var95": 41.0, "cvar95": 52.0,
                                  "prob_queda": {0.02: 0.4, 0.04: 0.2, 0.06: 0.1}})
    assert p["erros"] == {}
    assert p["resultado"]["dias_uteis"] == 3
    assert set(p["correlacoes"]) == {"AAPL"}
    assert p["posicao"]["pregoes"] == 6
    texto = painel.texto_painel(p)
    for trecho in ("QUANTITATIVE PANEL FOR NVDA", "Theme A", "Theme B", "Theme C", "Theme D",
                   "Theme E", "12-month momentum", "Hamilton model", "VIX", "VaR95",
                   "AAPL", "1-week horizon has been reached", "-2%: 40%",
                   "Next earnings release (Yahoo calendar): 2026-10-28, in about 3",
                   "latest quarter 30.0% (same quarter a year earlier: 20.0%)",
                   "last 4 quarters to 2024-12-31"):
        assert trecho in texto, trecho
    assert "unavailable" not in texto
    log = painel.resumo_para_log(p)
    assert log["days_held"] == 6 and log["panel_errors"] == "" and log["risk5_var95"] == 41.0
    assert log["earnings_bdays"] == 3


def test_fonte_fora_do_ar_vira_linha_indisponivel_e_nao_trava():
    rng = np.random.default_rng(6)
    precos = {"NVDA": tabela(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400))))}

    def balanco_quebrado(simbolo):
        raise TimeoutError("yahoo fora")
    p = painel.calcular_painel("NVDA", "2026-10-23", carregar_precos=carregador(precos),
                               carregar_balancos=balanco_quebrado,
                               carregar_calendario=lambda s: [])
    assert {"precos_spy", "precos_vix", "balancos", "resultado"} <= set(p["erros"])
    assert p["erros"]["resultado"] == "sem dado"
    texto = painel.texto_painel(p)
    assert "SPY unavailable" in texto and "do not guess those values" in texto
    assert "Open position: none" in texto


def test_sem_precos_da_acao_o_painel_ainda_sai():
    p = painel.calcular_painel("NVDA", "2026-10-23", carregar_precos=carregador({}),
                               carregar_balancos=lambda s: (None, None),
                               carregar_calendario=lambda s: [pd.Timestamp("2026-11-19")])
    texto = painel.texto_painel(p)
    assert p["erros"]["lucratividade"] == "tabelas trimestrais vazias"
    assert "precos" in p["erros"] and "12-month momentum (return from 12 months ago to 1 " \
        "month ago): unavailable" in texto


def test_precos_com_fuso_horario_e_linhas_fora_de_ordem():
    df = tabela(range(1, 21))
    df["Date"] = df["Date"].dt.tz_localize("America/New_York")
    df = df.iloc[::-1]
    pronto = painel.preparar_precos(df)
    assert pronto["Close"].iloc[-1] == 20 and pronto["Date"].dt.tz is None


def test_linha_sem_dado_sem_excecao_tambem_fica_registrada():
    # antes, a lucratividade da AMZN saiu "unavailable" com panel_errors vazio
    precos = {s: tabela(100 * np.exp(np.cumsum(np.random.default_rng(7).normal(0, 0.01, 400))))
              for s in ("NVDA", "SPY", "^VIX")}
    dre, bal = balancos(5)
    p = painel.calcular_painel("NVDA", "2026-10-23", carregar_precos=carregador(precos),
                               carregar_balancos=lambda s: (dre.drop(index="Gross Profit"), bal),
                               carregar_calendario=lambda s: [pd.Timestamp("2026-11-19")])
    assert p["erros"] == {"lucratividade": "sem a conta Gross Profit"}
    assert painel.resumo_para_log(p)["panel_errors"] == "lucratividade"
    assert "do not guess those values" in painel.texto_painel(p)


def test_nenhum_carregador_padrao_e_chamado_quando_ha_injecao(monkeypatch):
    for nome in ("carregar_precos_padrao", "carregar_balancos_padrao",
                 "carregar_calendario_padrao"):
        monkeypatch.setattr(painel, nome, lambda *a, n=nome: pytest.fail(f"{n} chamado"))
    painel.calcular_painel("NVDA", "2026-10-23", carregar_precos=carregador({}),
                           carregar_balancos=lambda s: (None, None),
                           carregar_calendario=lambda s: [])

"""
FASE 3 - PAINEL QUANTITATIVO da camada academica.

O codigo (nao o modelo de linguagem) calcula, para cada acao, os numeros que a ficha
academica (materiais/ficha_academica.md) manda os agentes usarem:

  Tema A  momentum de 12 meses (sem o ultimo mes) e distancia das medias de 50 e 200 dias
  Tema B  retorno de 1, 5 e 20 pregoes e o tamanho do movimento de 5 dias em desvios-padrao
  Tema C  lucratividade (lucro bruto / ativos e margem operacional dos ultimos 4 trimestres;
          margem do ultimo trimestre contra a do mesmo trimestre um ano antes)
  Tema D  volatilidade de 20 e 60 pregoes, ATR, regime de Hamilton (SPY e a acao), VIX,
          proxima divulgacao de resultado (dentro ou fora da janela de 5 pregoes),
          correlacao com as posicoes abertas e o risco de 5 pregoes sem stop (simulacao.py)
  Tema E  posicao aberta: resultado e pregoes desde a compra (aviso ao completar 5)

Os DADOS vem das mesmas fontes da Fase 2: precos diarios do Yahoo pelo carregador oficial
do TradingAgents (mesmo cache em disco), balancos trimestrais do Yahoo e o calendario de
resultados do Yahoo (a data que os analistas ja encontram nas noticias).

As funcoes de calculo sao puras (recebem tabelas, devolvem numeros) e sao testadas com
dados inventados de resposta conhecida (tests/test_painel.py). Se um calculo falhar, o
painel mostra "unavailable" naquela linha e a analise segue: o painel nunca trava a rodada.
"""
import math
import warnings

import numpy as np
import pandas as pd

PREGOES_ANO = 252
HORIZONTE = 5                       # swing trade: 2 a 5 pregoes (decisao do usuario)
JANELA_REGIME = 3 * PREGOES_ANO     # 3 anos de retornos diarios para o modelo de Hamilton


# ------------------------------------------------------------------ utilitarios
def _fechamentos(df):
    return pd.Series(df["Close"].to_numpy(dtype=float), index=pd.to_datetime(df["Date"]))


def _ok(valor):
    return valor is not None and not (isinstance(valor, float) and (math.isnan(valor)
                                                                   or math.isinf(valor)))


def preparar_precos(df):
    """Ordena por data, tira linhas sem fechamento e devolve so as colunas usadas."""
    if df is None or len(df) == 0:
        raise ValueError("sem precos")
    tabela = df.copy()
    if "Date" not in tabela.columns:
        tabela = tabela.reset_index().rename(columns={"index": "Date"})
    datas = pd.to_datetime(tabela["Date"])
    if datas.dt.tz is not None:
        datas = datas.dt.tz_localize(None)
    tabela["Date"] = datas
    tabela = tabela.dropna(subset=["Close"]).sort_values("Date")
    tabela = tabela.drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)
    for coluna in ("Open", "High", "Low"):
        if coluna not in tabela.columns:
            tabela[coluna] = tabela["Close"]
        tabela[coluna] = tabela[coluna].fillna(tabela["Close"])
    return tabela[["Date", "Open", "High", "Low", "Close"]]


# ------------------------------------------------------------------ Tema A
def momentum_12_1(df):
    """Retorno de 12 meses atras ate 1 mes atras (252 e 21 pregoes), como em Jegadeesh e
    Titman (1993): o ultimo mes fica de fora por causa da reversao de curto prazo."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < PREGOES_ANO + 1:
        return None
    return c[-22] / c[-(PREGOES_ANO + 1)] - 1


def distancia_media(df, n):
    """Fechamento contra a media simples de n pregoes: +0.05 = 5% acima da media."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < n:
        return None
    return c[-1] / c[-n:].mean() - 1


# ------------------------------------------------------------------ Tema B
def retorno(df, n):
    """Retorno dos ultimos n pregoes."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < n + 1:
        return None
    return c[-1] / c[-(n + 1)] - 1


def z_movimento(df, n=HORIZONTE, janela=PREGOES_ANO):
    """Quantos desvios-padrao o retorno dos ultimos n pregoes fica da media dos retornos de
    n pregoes do ultimo ano (|z| >= 2 = movimento fora do comum)."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < janela + n + 1:
        return None
    log = np.log(c)
    moves = log[n:] - log[:-n]                  # retornos (log) de n pregoes, sobrepostos
    historico = moves[-(janela + 1):-1]
    desvio = historico.std(ddof=1)
    if not desvio > 0:
        return None
    return float((moves[-1] - historico.mean()) / desvio)


# ------------------------------------------------------------------ Tema D
def volatilidade(df, n):
    """Desvio-padrao dos retornos diarios (log) dos ultimos n pregoes, anualizado."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < n + 1:
        return None
    r = np.diff(np.log(c[-(n + 1):]))
    return float(r.std(ddof=1) * math.sqrt(PREGOES_ANO))


def atr_percentual(df, n=14):
    """ATR de Wilder (1978) em % do ultimo fechamento (media de Wilder da amplitude real)."""
    if len(df) < n + 1:
        return None
    alta, baixa, fech = (df[k].to_numpy(dtype=float) for k in ("High", "Low", "Close"))
    anterior = np.r_[np.nan, fech[:-1]]
    amplitude = np.nanmax(np.vstack([alta - baixa, np.abs(alta - anterior),
                                     np.abs(baixa - anterior)]), axis=0)[1:]
    atr = amplitude[:n].mean()
    for valor in amplitude[n:]:
        atr = (atr * (n - 1) + valor) / n
    return float(atr / fech[-1])


def regime_hamilton(df, janela=JANELA_REGIME):
    """
    Modelo de mudanca de regime de Hamilton (1989), pela statsmodels: 2 regimes nos
    retornos diarios (em %), com media e variancia proprias. O regime "agitado" e o de
    maior variancia. Devolve {prob_agitado, vol_calmo, vol_agitado} (vols anualizadas)
    usando a probabilidade FILTRADA do ultimo dia (so usa dados ate aquele dia).
    """
    import statsmodels.api as sm

    c = df["Close"].to_numpy(dtype=float)
    if len(c) < 260:
        return None
    r = np.diff(np.log(c[-(janela + 1):])) * 100
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        modelo = sm.tsa.MarkovRegression(r, k_regimes=2, trend="c", switching_variance=True)
        # Maxima verossimilhanca com DOIS pontos de partida (o padrao da statsmodels e um de
        # regimes persistentes) e fica o de maior verossimilhanca: com um so, o ajuste pode
        # parar num otimo local que mistura os dias em vez de achar fases (visto em teste).
        candidatos = []
        for inicio in (None, np.array([0.98, 0.05, r.mean(), r.mean(), r.var() * 0.5,
                                       r.var() * 3])):
            try:
                ajuste = modelo.fit(start_params=inicio, disp=False)
                if np.isfinite(ajuste.llf):
                    candidatos.append(ajuste)
            except Exception:  # noqa: BLE001
                continue
    if not candidatos:
        return None
    ajuste = max(candidatos, key=lambda a: a.llf)
    parametros = dict(zip(modelo.param_names, np.asarray(ajuste.params, dtype=float)))
    variancias = [parametros[f"sigma2[{i}]"] for i in range(2)]
    agitado = int(np.argmax(variancias))
    calmo = 1 - agitado
    fica = parametros["p[0->0]"] if agitado == 0 else 1 - parametros["p[1->0]"]
    prob = float(np.asarray(ajuste.filtered_marginal_probabilities)[-1, agitado])
    anual = math.sqrt(PREGOES_ANO) / 100
    return {"prob_agitado": prob,
            "vol_calmo": math.sqrt(variancias[calmo]) * anual,
            "vol_agitado": math.sqrt(variancias[agitado]) * anual,
            "duracao_agitado": (1 / (1 - fica)) if fica < 1 else None}


def nivel_vix(df):
    """Ultimo VIX e o percentual do ultimo ano em que ele esteve abaixo do valor de hoje."""
    c = df["Close"].to_numpy(dtype=float)
    if len(c) < 2:
        return None
    ano = c[-PREGOES_ANO:]
    return {"vix": float(c[-1]), "percentil": float((ano[:-1] < c[-1]).mean())}


def correlacao(df_a, df_b, janela=PREGOES_ANO):
    """Correlacao dos retornos diarios das duas acoes no ultimo ano (datas em comum)."""
    a = _fechamentos(df_a).pct_change()
    b = _fechamentos(df_b).pct_change()
    juntos = pd.concat([a, b], axis=1, join="inner").dropna().tail(janela)
    if len(juntos) < 60:
        return None
    return float(juntos.iloc[:, 0].corr(juntos.iloc[:, 1]))


# ------------------------------------------------------------------ Tema C
def _linha(tabela, *nomes):
    for nome in nomes:
        if tabela is not None and nome in tabela.index:
            return tabela.loc[nome]
    return None


def _serie(tabela, *nomes):
    """Linha da tabela do Yahoo como serie numerica indexada pela data (sem datas vazias)."""
    linha = _linha(tabela, *nomes)
    if linha is None:
        return None
    serie = pd.Series(pd.to_numeric(linha, errors="coerce").to_numpy(dtype=float),
                      index=pd.to_datetime(linha.index))
    return serie.dropna().sort_index(ascending=False)


def _completas(*series):
    """Datas (mais recente primeiro) em que TODAS as series tem valor."""
    if any(s is None or s.empty for s in series):
        return None
    juntas = pd.concat(list(series), axis=1, join="inner").dropna()
    return juntas.sort_index(ascending=False)


def _quatro_seguidos(datas):
    """As 4 datas (mais recente primeiro) sao trimestres seguidos (60 a 120 dias entre si)."""
    return len(datas) >= 4 and all(60 <= (datas[i] - datas[i + 1]).days <= 120
                                   for i in range(3))


def lucratividade(dre_trimestral, balanco_trimestral):
    """
    A partir das tabelas trimestrais do Yahoo (linhas = contas, colunas = datas). Usa os
    4 trimestres SEGUIDOS mais recentes em que as contas tem valor (o Yahoo as vezes traz
    uma coluna vazia ou incompleta):
      bruta_ativos      : lucro bruto dos 4 trimestres / ativo total mais recente
                          (Novy-Marx, 2013)
      margem_op         : lucro operacional / receita dos 4 trimestres
      margem_tri        : margem operacional do ultimo trimestre
      margem_tri_ano_ant: a do mesmo trimestre um ano antes (o Yahoo costuma trazer so
                          uns 5 trimestres: comparar 4 contra 4 anteriores quase nunca da)
      trimestre         : data do ultimo trimestre usado
      faltando          : o que nao deu para calcular e por que (vai para "erros")
    """
    res = {"bruta_ativos": None, "margem_op": None, "margem_tri": None,
           "margem_tri_ano_ant": None, "trimestre": None, "faltando": []}
    if dre_trimestral is None or balanco_trimestral is None \
            or len(dre_trimestral) == 0 or len(balanco_trimestral) == 0:
        res["faltando"].append("tabelas trimestrais vazias")
        return res
    receita = _serie(dre_trimestral, "Total Revenue", "Operating Revenue")
    bruto = _serie(dre_trimestral, "Gross Profit")
    operacional = _serie(dre_trimestral, "Operating Income",
                         "Total Operating Income As Reported")
    ativos = _serie(balanco_trimestral, "Total Assets")
    for nome, serie in (("Total Revenue", receita), ("Gross Profit", bruto),
                        ("Operating Income", operacional), ("Total Assets", ativos)):
        if serie is None or serie.empty:
            res["faltando"].append(f"sem a conta {nome}")

    margens = _completas(operacional, receita)
    if margens is not None and len(margens):
        datas = list(margens.index)
        ultimo = datas[0]
        res["trimestre"] = str(ultimo.date())
        if margens.iloc[0, 1]:
            res["margem_tri"] = float(margens.iloc[0, 0] / margens.iloc[0, 1])
        ano_antes = [d for d in datas[1:] if 330 <= (ultimo - d).days <= 400]
        if ano_antes and margens.loc[ano_antes[0]].iloc[1]:
            linha = margens.loc[ano_antes[0]]
            res["margem_tri_ano_ant"] = float(linha.iloc[0] / linha.iloc[1])
        elif not ano_antes:
            res["faltando"].append("margem: sem o mesmo trimestre um ano antes")
        if _quatro_seguidos(datas):
            quatro = margens.iloc[:4]
            if quatro.iloc[:, 1].sum():
                res["margem_op"] = float(quatro.iloc[:, 0].sum() / quatro.iloc[:, 1].sum())
        else:
            res["faltando"].append(f"margem: so {len(datas)} trimestre(s) seguidos completos")
    brutos = _completas(bruto)
    if brutos is not None and ativos is not None and not ativos.empty:
        datas = list(brutos.index)
        if _quatro_seguidos(datas) and ativos.iloc[0]:
            res["bruta_ativos"] = float(brutos.iloc[:4, 0].sum() / ativos.iloc[0])
        else:
            res["faltando"].append(f"lucro bruto: so {len(datas)} trimestre(s) seguidos")
    if not res["faltando"] and not any(_ok(res[k]) for k in ("bruta_ativos", "margem_op",
                                                               "margem_tri")):
        res["faltando"].append("nenhum trimestre com as contas completas")
    return res


# ------------------------------------------------------------------ resultado trimestral
def proximo_resultado(datas_resultado, data_analise):
    """
    Proxima divulgacao de resultado (calendario do Yahoo) contada em dias uteis a partir da
    data da analise (sem feriados: e aproximado). 0 = hoje; 1 a 5 = dentro da janela de
    5 pregoes de uma compra feita no proximo pregao. Com duas datas, o Yahoo da uma faixa
    (data ainda nao confirmada). -> {"data", "data_fim", "dias_uteis", "passou"} ou None.
    """
    datas = sorted({str(pd.Timestamp(d).date()) for d in (datas_resultado or [])
                    if d is not None and not pd.isna(d)})
    if not datas:
        return None
    hoje = np.datetime64(str(pd.Timestamp(data_analise).date()), "D")
    futuras = [d for d in datas if np.datetime64(d, "D") >= hoje]
    if not futuras:
        return {"data": datas[-1], "data_fim": None, "dias_uteis": None, "passou": True}
    inicio = futuras[0]
    fim = futuras[-1] if len(futuras) > 1 else None
    return {"data": inicio, "data_fim": fim, "passou": False,
            "dias_uteis": int(np.busday_count(hoje, np.datetime64(inicio, "D")))}


# ------------------------------------------------------------------ Tema E
def pregoes_desde(df, data_compra):
    """Pregoes desde a compra, contando o proprio dia da compra (comprou hoje -> 1)."""
    if not data_compra:
        return None
    datas = pd.to_datetime(df["Date"])
    return int((datas >= pd.Timestamp(data_compra)).sum())


# ------------------------------------------------------------------ painel
def carregar_precos_padrao(simbolo, data):
    from tradingagents.dataflows.vendors.yahoo.ohlcv import load_ohlcv
    return load_ohlcv(simbolo, data)


def carregar_balancos_padrao(simbolo):
    import yfinance as yf
    from tradingagents.dataflows.symbols import normalize_symbol
    from tradingagents.dataflows.vendors.yahoo.common import yf_retry

    papel = yf.Ticker(normalize_symbol(simbolo))
    dre = yf_retry(lambda: papel.quarterly_income_stmt)
    balanco = yf_retry(lambda: papel.quarterly_balance_sheet)
    return dre, balanco


def carregar_calendario_padrao(simbolo):
    """Datas da proxima divulgacao de resultado no calendario do Yahoo (1 ou 2 datas)."""
    import yfinance as yf
    from tradingagents.dataflows.symbols import normalize_symbol
    from tradingagents.dataflows.vendors.yahoo.common import yf_retry

    calendario = yf_retry(lambda: yf.Ticker(normalize_symbol(simbolo)).calendar) or {}
    return list(calendario.get("Earnings Date") or [])


def calcular_painel(ativo, data, posicoes=None, datas_compra=None,
                    carregar_precos=None, carregar_balancos=None, simular_risco=None,
                    carregar_calendario=None):
    """
    Calcula o painel de UMA acao. Nunca levanta excecao.

    ativo        : 'NVDA'
    data         : data da analise ('AAAA-MM-DD', Nova York); so precos ate ela
    posicoes     : {simbolo: {"qty", "preco_medio", ...}} da conta (Alpaca)
    datas_compra : {simbolo: 'AAAA-MM-DD'} data da ultima compra executada
    carregar_*   : injetaveis nos testes; padrao = carregadores do TradingAgents/Yahoo
    simular_risco: funcao(df) -> dict do risco de 5 pregoes sem stop (simulacao.py)

    Devolve dict com os valores (None = indisponivel), "erros" e "precos" (a tabela da
    acao, usada depois pela simulacao da proposta do Trader). Toda linha que sai
    "unavailable" tem o motivo em "erros" (excecao, ou "sem dado" quando a fonte respondeu
    mas sem o necessario), que vai para a coluna panel_errors do CSV.
    """
    carregar_precos = carregar_precos or carregar_precos_padrao
    carregar_balancos = carregar_balancos or carregar_balancos_padrao
    carregar_calendario = carregar_calendario or carregar_calendario_padrao
    posicoes = posicoes or {}
    datas_compra = datas_compra or {}
    p = {"ativo": ativo, "data": data, "erros": {}, "precos": None, "ultimo_pregao": None}

    def tentar(nome, funcao):
        try:
            valor = funcao()
        except Exception as erro:  # noqa: BLE001
            p["erros"][nome] = f"{type(erro).__name__}: {str(erro)[:160]}"
            return None
        if valor is None or (isinstance(valor, float) and not _ok(valor)):
            p["erros"][nome] = "sem dado"
            return None
        return valor

    df = tentar("precos", lambda: preparar_precos(carregar_precos(ativo, data)))
    if df is not None:
        p["precos"] = df
        p["ultimo_pregao"] = str(df["Date"].iloc[-1].date())
        p["fechamento"] = float(df["Close"].iloc[-1])
        p["momentum_12_1"] = tentar("momentum", lambda: momentum_12_1(df))
        p["dist_mm50"] = tentar("mm50", lambda: distancia_media(df, 50))
        p["dist_mm200"] = tentar("mm200", lambda: distancia_media(df, 200))
        p["ret1"] = tentar("ret1", lambda: retorno(df, 1))
        p["ret5"] = tentar("ret5", lambda: retorno(df, 5))
        p["ret20"] = tentar("ret20", lambda: retorno(df, 20))
        p["z5"] = tentar("z5", lambda: z_movimento(df))
        p["vol20"] = tentar("vol20", lambda: volatilidade(df, 20))
        p["vol60"] = tentar("vol60", lambda: volatilidade(df, 60))
        p["atr_pct"] = tentar("atr", lambda: atr_percentual(df))
        p["regime_acao"] = tentar("regime_acao", lambda: regime_hamilton(df))
        if simular_risco is not None:
            p["risco_5d"] = tentar("risco_5d", lambda: simular_risco(df))

    spy = tentar("precos_spy", lambda: preparar_precos(carregar_precos("SPY", data)))
    p["regime_spy"] = tentar("regime_spy", lambda: regime_hamilton(spy)) if spy is not None \
        else None
    vix = tentar("precos_vix", lambda: preparar_precos(carregar_precos("^VIX", data)))
    p["vix"] = tentar("vix", lambda: nivel_vix(vix)) if vix is not None else None

    balancos = tentar("balancos", lambda: carregar_balancos(ativo))
    p["lucro"] = tentar("lucratividade", lambda: lucratividade(*balancos)) if balancos else None
    if p["lucro"] and p["lucro"].get("faltando"):
        p["erros"]["lucratividade"] = "; ".join(p["lucro"]["faltando"])[:200]
    p["resultado"] = tentar("resultado", lambda: proximo_resultado(carregar_calendario(ativo),
                                                                     data))

    p["correlacoes"] = {}
    for simbolo in sorted(posicoes):
        if simbolo == ativo or df is None:
            continue
        outro = tentar(f"precos_{simbolo}", lambda s=simbolo: preparar_precos(
            carregar_precos(s, data)))
        if outro is not None:
            valor = tentar(f"correlacao_{simbolo}", lambda o=outro: correlacao(df, o))
            if _ok(valor):
                p["correlacoes"][simbolo] = valor

    pos = posicoes.get(ativo)
    if pos and float(pos.get("qty") or 0) > 0:
        preco = p.get("fechamento") or pos.get("preco_atual")
        medio = float(pos.get("preco_medio") or 0)
        p["posicao"] = {
            "qty": float(pos["qty"]), "preco_medio": medio,
            "resultado": (preco / medio - 1) if (preco and medio) else None,
            "pregoes": pregoes_desde(df, datas_compra.get(ativo)) if df is not None else None,
            "data_compra": datas_compra.get(ativo)}
    else:
        p["posicao"] = None
    return p


# ------------------------------------------------------------------ texto
def _pct(v, casas=1, sinal=True):
    if not _ok(v):
        return "unavailable"
    return f"{v * 100:+.{casas}f}%" if sinal else f"{v * 100:.{casas}f}%"


def _regime_txt(reg):
    if not reg:
        return "unavailable"
    duracao = reg.get("duracao_agitado")
    if _ok(duracao) and duracao < 2:
        persistencia = ("; the regimes are not persistent, so treat this as a weak signal")
    elif _ok(duracao):
        persistencia = f", typically lasting about {duracao:.0f} trading days"
    else:
        persistencia = ""
    return (f"{reg['prob_agitado'] * 100:.0f}% probability of the turbulent regime "
            f"(turbulent regime volatility {reg['vol_agitado'] * 100:.0f}%/yr"
            f"{persistencia}; calm regime {reg['vol_calmo'] * 100:.0f}%/yr)")


def _resultado_txt(res):
    if not res:
        return "unavailable"
    if res.get("passou"):
        return (f"the latest date in the calendar ({res['data']}) has passed and the next one "
                "is not published yet")
    dias = res["dias_uteis"]
    quando = (f"between {res['data']} and {res['data_fim']} (date not confirmed yet)"
              if res.get("data_fim") else res["data"])
    if dias == 0:
        return (f"{quando}, today: if it comes after the close, the market reacts at the "
                "next open, which is when a new buy would be entered")
    if dias <= HORIZONTE:
        return (f"{quando}, in about {dias} trading day(s): INSIDE the 5-day holding window "
                "of a buy made at the next open. A results announcement can move the price "
                "sharply overnight, a stop cannot protect against an opening gap, and the "
                "simulations resample ordinary days of the past year, so they probably "
                "understate the risk of this window")
    return f"{quando}, in about {dias} trading days (after the 5-day holding window)"


def texto_painel(p):
    """O painel em ingles, no formato que vai para o prompt dos agentes."""
    ativo = p["ativo"]
    linhas = [
        f"QUANTITATIVE PANEL FOR {ativo} (computed by code, not by an agent; daily prices "
        f"up to {p.get('ultimo_pregao') or 'unavailable'}; analysis date {p['data']}). "
        "Use these numbers exactly as given.",
        "Theme A (slow background trend: months, not the next five days)",
        f"- 12-month momentum (return from 12 months ago to 1 month ago): "
        f"{_pct(p.get('momentum_12_1'))}",
        f"- Distance of the last close from the 50-day average: {_pct(p.get('dist_mm50'))}; "
        f"from the 200-day average: {_pct(p.get('dist_mm200'))}",
        "Theme B (short-term move: days and weeks; a recent rally or drop is Theme B, "
        "not Theme A)",
        f"- Recent move (return over the last 1 / 5 / 20 trading days): "
        f"{_pct(p.get('ret1'))} / {_pct(p.get('ret5'))} / {_pct(p.get('ret20'))}",
    ]
    z = p.get("z5")
    linhas.append("- Size of the 5-day move: " + (
        f"{z:+.1f} standard deviations versus the 5-day moves of the last year "
        "(beyond +/-2 is unusual)" if _ok(z) else "unavailable"))
    lucro = p.get("lucro") or {}
    ate = f" to {lucro['trimestre']}" if lucro.get("trimestre") else ""
    linhas += [
        "Theme C",
        f"- Profitability (last 4 quarters{ate}): gross profit / total assets "
        f"{_pct(lucro.get('bruta_ativos'), sinal=False)}; operating margin "
        f"{_pct(lucro.get('margem_op'), sinal=False)}; operating margin of the latest "
        f"quarter {_pct(lucro.get('margem_tri'), sinal=False)} (same quarter a year earlier: "
        f"{_pct(lucro.get('margem_tri_ano_ant'), sinal=False)})",
        "Theme D",
        f"- Volatility (annualized): last 20 trading days {_pct(p.get('vol20'), 0, False)}; "
        f"last 60 {_pct(p.get('vol60'), 0, False)}; ATR(14) = "
        f"{_pct(p.get('atr_pct'), 2, False)} of the price",
        f"- Market regime (Hamilton model, 3 years of daily returns): SPY "
        f"{_regime_txt(p.get('regime_spy'))}",
        f"- Stock regime (same model): {ativo} {_regime_txt(p.get('regime_acao'))}",
    ]
    vix = p.get("vix")
    linhas.append("- VIX: " + (f"{vix['vix']:.1f} (higher than {vix['percentil'] * 100:.0f}% "
                               "of the last year's closes)" if vix else "unavailable"))
    linhas.append("- Next earnings release (Yahoo calendar): "
                  + _resultado_txt(p.get("resultado")))
    risco = p.get("risco_5d")
    if risco:
        quedas = " / ".join(f"-{int(x * 100)}%: {v * 100:.0f}%"
                            for x, v in sorted(risco["prob_queda"].items()))
        linhas += [
            f"- 5-day risk WITHOUT a stop (Monte Carlo, {risco['caminhos']:,} paths, buying "
            f"at the next open): loss not exceeded in 95% of paths (VaR95) "
            f"US$ {risco['var95']:.0f} per US$ 1,000; average loss in the worst 5% "
            f"US$ {risco['cvar95']:.0f}",
            f"- Probability that the price touches each level below the last close within 5 "
            f"days (useful to place a stop beyond normal noise): {quedas}",
        ]
    else:
        linhas.append("- 5-day risk simulation: unavailable")
    if p.get("correlacoes"):
        linhas.append("- Correlation of daily returns (last year) with open positions: "
                      + ", ".join(f"{s} {v:.2f}" for s, v in p["correlacoes"].items()))
    else:
        linhas.append("- Correlation with open positions: no other open position")
    linhas.append("Theme E")
    pos = p.get("posicao")
    if pos:
        dias = pos.get("pregoes")
        aviso = ""
        if dias is not None and dias >= HORIZONTE:
            aviso = (" -> the 1-week horizon has been reached: re-evaluate explicitly whether "
                     "to keep or close it")
        linhas.append(
            f"- Open position: {pos['qty']:g} shares, average price {pos['preco_medio']:.2f}, "
            f"result {_pct(pos.get('resultado'))}, held for "
            + (f"{dias} trading day(s)" if dias is not None else "an unknown number of days")
            + aviso)
    else:
        linhas.append("- Open position: none")
    if p.get("erros"):
        linhas.append("(Some lines are unavailable today because a data source or a "
                      "calculation failed; do not guess those values.)")
    return "\n".join(linhas)


def resumo_para_log(p):
    """Os principais numeros do painel, prontos para o CSV (texto curto)."""
    def r(v, casas=4):
        return round(v, casas) if _ok(v) else ""
    reg_spy, reg = p.get("regime_spy") or {}, p.get("regime_acao") or {}
    pos = p.get("posicao") or {}
    risco = p.get("risco_5d") or {}
    res = p.get("resultado") or {}
    return {
        "momentum_12_1": r(p.get("momentum_12_1")), "ret5": r(p.get("ret5")),
        "move5_z": r(p.get("z5"), 2), "vol20": r(p.get("vol20")),
        "regime_spy": r(reg_spy.get("prob_agitado"), 3),
        "regime_stock": r(reg.get("prob_agitado"), 3),
        "vix": r((p.get("vix") or {}).get("vix"), 2),
        "risk5_var95": r(risco.get("var95"), 1),
        "days_held": pos.get("pregoes") if pos.get("pregoes") is not None else "",
        "earnings_bdays": res.get("dias_uteis") if res.get("dias_uteis") is not None else "",
        "panel_errors": ";".join(sorted(p.get("erros") or {})),
    }

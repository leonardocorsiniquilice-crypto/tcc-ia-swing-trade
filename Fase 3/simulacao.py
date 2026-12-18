"""
FASE 3 - SIMULACAO DE MONTE CARLO de uma operacao de swing trade (Tema D da ficha).

O que se simula (igual ao que a ordem "bracket" faz na Alpaca):
  - compra a mercado na ABERTURA do proximo pregao;
  - stop (se houver) e alvo (se houver) valem do primeiro dia ate o 5o pregao;
  - se a acao ABRE abaixo do stop (gap), sai na abertura, com perda maior que a do stop;
  - se o stop e o alvo sao tocados no mesmo dia, conta o stop (hipotese conservadora);
  - sem saida ate o 5o pregao, vale o fechamento do 5o pregao.

Como os cenarios sao gerados: reamostragem em blocos ("stationary bootstrap" de Politis
e Romano, pela biblioteca arch) dos pregoes REAIS do ultimo ano da propria acao. Cada
pregao sorteado traz junto a abertura, a maxima, a minima e o fechamento relativos ao
fechamento anterior; os blocos (media de 5 pregoes) preservam semanas agitadas em
sequencia. 10.000 trajetorias, semente fixa por acao e data (o resultado se repete).

Base teorica: Glasserman (2004) para Monte Carlo; Jorion (2007) para o VaR;
Kaminski e Lo (2014) para o papel do stop.

Textos para os agentes: texto_proposta (logo depois do Trader, com o stop e o alvo dele) e
texto_ordem (a ORDEM EXATA, mostrada ao Gestor na confirmacao, confirmacao.py). Como a
reamostragem nao usa os sinais de hoje, o resultado medio e medida de risco, nao previsao
do ganho da operacao; o texto diz isso aos agentes.
"""
import hashlib

import numpy as np

CAMINHOS = 10_000
DIAS = 5
BLOCO_MEDIO = 5
JANELA = 252
NIVEIS_TOQUE = (0.02, 0.04, 0.06)


def semente_para(ativo, data):
    """Semente fixa por acao e data: rodar de novo da o mesmo resultado."""
    return int(hashlib.sha256(f"{ativo}|{data}".encode()).hexdigest()[:8], 16)


def barras_relativas(df, janela=JANELA):
    """Abertura, maxima, minima e fechamento de cada pregao divididos pelo fechamento anterior."""
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("Open", "High", "Low", "Close"))
    if len(c) < 60:
        raise ValueError("historico curto demais para simular (menos de 60 pregoes)")
    ant = c[:-1]
    ro, rh, rl, rc = o[1:] / ant, h[1:] / ant, l[1:] / ant, c[1:] / ant
    # dados com defeito (maxima abaixo do fechamento etc.) sao corrigidos para o envelope
    rh = np.maximum.reduce([rh, ro, rc])
    rl = np.minimum.reduce([rl, ro, rc])
    validos = np.isfinite(ro) & np.isfinite(rh) & np.isfinite(rl) & np.isfinite(rc) & (rc > 0)
    ro, rh, rl, rc = (x[validos][-janela:] for x in (ro, rh, rl, rc))
    return ro, rh, rl, rc


def indices_bootstrap(n_historico, caminhos=CAMINHOS, dias=DIAS, bloco=BLOCO_MEDIO, semente=0):
    """Matriz (caminhos x dias) de indices de pregoes sorteados em blocos (arch)."""
    from arch.bootstrap import StationaryBootstrap

    bs = StationaryBootstrap(bloco, np.arange(n_historico), seed=semente)
    indices = np.empty((caminhos, dias), dtype=int)
    for i, (dados, _) in enumerate(bs.bootstrap(caminhos)):
        indices[i] = dados[0][:dias]
    return indices


def simular(df, stop=None, alvo=None, dias=DIAS, caminhos=CAMINHOS, bloco=BLOCO_MEDIO,
            semente=0, niveis=NIVEIS_TOQUE):
    """
    Simula a compra de US$ 1.000 na proxima abertura. Devolve dict com:
      prob_stop, prob_alvo   : chance de sair pelo stop / pelo alvo em `dias` pregoes
      var95, cvar95          : perda (US$, por US$ 1.000) nao superada em 95% dos cenarios,
                               e a perda media nos 5% piores
      resultado_medio        : resultado medio (US$, por US$ 1.000)
      faixa                  : precos do fechamento do ultimo dia SEM saida (5%, 50%, 95%)
      prob_queda / prob_alta : chance de tocar -2/-4/-6% e +2/+4/+6% do ultimo fechamento
    """
    ro, rh, rl, rc = barras_relativas(df)
    p0 = float(df["Close"].to_numpy(dtype=float)[-1])
    idx = indices_bootstrap(len(rc), caminhos, dias, bloco, semente)
    O, H, L, C = ro[idx], rh[idx], rl[idx], rc[idx]
    fech_ant = p0 * np.cumprod(np.hstack([np.ones((caminhos, 1)), C[:, :-1]]), axis=1)
    abre, alta, baixa, fecha = fech_ant * O, fech_ant * H, fech_ant * L, fech_ant * C
    entrada = abre[:, 0]

    saida = fecha[:, -1].copy()
    motivo = np.zeros(caminhos, dtype=int)          # 0 = fim do prazo, 1 = stop, 2 = alvo
    aberta = np.ones(caminhos, dtype=bool)
    for k in range(dias):
        if stop is not None:
            gap = abre[:, k] <= stop
            toque = baixa[:, k] <= stop
            por_gap, por_toque = aberta & gap, aberta & ~gap & toque
            saida[por_gap] = abre[por_gap, k]
            saida[por_toque] = stop
            motivo[por_gap | por_toque] = 1
            aberta &= ~(por_gap | por_toque)
        if alvo is not None:
            gap = abre[:, k] >= alvo
            toque = alta[:, k] >= alvo
            por_gap, por_toque = aberta & gap, aberta & ~gap & toque
            saida[por_gap] = abre[por_gap, k]
            saida[por_toque] = alvo
            motivo[por_gap | por_toque] = 2
            aberta &= ~(por_gap | por_toque)

    resultado = (saida / entrada - 1) * 1000.0
    corte = np.percentile(resultado, 5)
    minimo, maximo = baixa.min(axis=1), alta.max(axis=1)
    return {
        "caminhos": int(caminhos), "dias": int(dias), "preco_ref": p0,
        "stop": stop, "alvo": alvo,
        "prob_stop": float((motivo == 1).mean()) if stop is not None else None,
        "prob_alvo": float((motivo == 2).mean()) if alvo is not None else None,
        "var95": float(-corte),
        "cvar95": float(-resultado[resultado <= corte].mean()),
        "resultado_medio": float(resultado.mean()),
        "faixa": [float(x) for x in np.percentile(fecha[:, -1], [5, 50, 95])],
        "prob_queda": {x: float((minimo <= p0 * (1 - x)).mean()) for x in niveis},
        "prob_alta": {x: float((maximo >= p0 * (1 + x)).mean()) for x in niveis},
    }


CABECALHO_ORDEM = ("ACADEMIC SIMULATION OF THE EXACT ORDER (Theme D; computed by code, not by "
                   "an agent)")


def texto_proposta(res, acao):
    """Texto (ingles) acrescentado a proposta do Trader para a equipe de risco e o Gestor."""
    cab = ("ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL (Theme D; computed by code, not by "
           "an agent)")
    if res is None:
        return f"{cab}\n- Not computed: the Trader did not propose a buy ({acao or 'no action'})."
    return _texto_simulacao(cab, res, quem="Proposed")


def texto_ordem(res):
    """
    Texto (ingles) da simulacao da ORDEM EXATA (stop e alvo definitivos), mostrado ao
    Gestor na confirmacao final antes de qualquer compra (confirmacao.py).
    """
    if res is None:
        return (f"{CABECALHO_ORDEM}\n- Unavailable today (the calculation failed or there "
                "were no prices); do not guess its values.")
    return _texto_simulacao(CABECALHO_ORDEM, res, quem="Order")


def _texto_simulacao(cab, res, quem):
    p0 = res["preco_ref"]
    linhas = [cab, f"- Setup: buy US$ 1,000 at the next open, hold up to {res['dias']} trading "
                   f"days, {res['caminhos']:,} Monte Carlo paths resampling the stock's own "
                   f"trading days of the last year; last close {p0:.2f}."]
    if res.get("stop") is not None:
        dist = (res["stop"] / p0 - 1) * 100
        linhas.append(f"- {quem} stop {res['stop']:.2f} ({dist:+.1f}% from the last close): "
                      f"probability of being stopped out within {res['dias']} days "
                      f"{res['prob_stop'] * 100:.0f}%.")
    else:
        linhas.append("- No stop was proposed: the figures below are for an unprotected "
                      "position (a stop is mandatory before any buy).")
    if res.get("alvo") is not None and res.get("prob_alvo") is not None:
        dist = (res["alvo"] / p0 - 1) * 100
        linhas.append(f"- {quem} target {res['alvo']:.2f} ({dist:+.1f}% from the last close): "
                      f"probability of reaching it within {res['dias']} days "
                      f"{res['prob_alvo'] * 100:.0f}%.")
        if res.get("prob_stop") is not None:
            nenhum = max(0.0, 1 - res["prob_stop"] - res["prob_alvo"])
            linhas.append(f"- Probability that neither the stop nor the target is reached "
                          f"(exit at the close of day {res['dias']}): {nenhum * 100:.0f}%.")
    else:
        linhas.append("- No target was proposed: the figures below assume no take-profit "
                      "(a target is mandatory before any buy).")
    linhas.append(f"- Loss not exceeded in 95% of paths (VaR95): US$ {res['var95']:.0f}; "
                  f"average loss in the worst 5% (CVaR95): US$ {res['cvar95']:.0f} "
                  "(gaps below the stop included).")
    linhas.append(f"- Average result: US$ {res['resultado_medio']:+.1f} per US$ 1,000 "
                  "(the paths resample the last year without today's signals: this measures "
                  "risk, it is not a forecast of this trade's edge).")
    f5, f50, f95 = res["faixa"]
    altas = " / ".join(f"+{int(x * 100)}%: {v * 100:.0f}%"
                       for x, v in sorted(res["prob_alta"].items()))
    linhas.append(f"- Price after {res['dias']} days without exits: 5% {f5:.2f} | median "
                  f"{f50:.2f} | 95% {f95:.2f}. Probability of touching each level above the "
                  f"last close (useful for a realistic target): {altas}.")
    return "\n".join(linhas)


def texto_final(res):
    """Uma linha para o registro: a operacao como ficou (stop e alvo definitivos)."""
    if res is None:
        return ""
    partes = [f"stop {res['prob_stop'] * 100:.0f}%" if res.get("prob_stop") is not None else "",
              f"alvo {res['prob_alvo'] * 100:.0f}%" if res.get("prob_alvo") is not None else "",
              f"VaR95 US$ {res['var95']:.0f}", f"medio US$ {res['resultado_medio']:+.1f}"]
    return "; ".join(p for p in partes if p)

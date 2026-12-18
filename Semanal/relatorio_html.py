"""
Relatorio semanal em HTML (um arquivo so, sem internet: estilo e grafico embutidos).
Recebe os dados ja calculados por revisao_semanal.py; aqui so ha apresentacao.
"""
from datetime import datetime
from html import escape

CORES = {"fase1": "var(--c1)", "fase2": "var(--c2)", "fase3": "var(--c3)", "SPY": "var(--cspy)"}

STATUS = {
    "ENVIADA": "ordem enviada",
    "HOLD": "nada a fazer (Hold)",
    "IGNORADA_JA_POSICIONADO": "compra ignorada: já tinha a ação",
    "IGNORADA_SEM_POSICAO": "venda ignorada: não tinha a ação",
    "IGNORADA_ORDEM_ABERTA": "ignorada: ordem pendente",
    "IGNORADA_NIVEIS_AUSENTES": "não comprou: faltou stop/alvo",
    "IGNORADA_NIVEIS_INVALIDOS": "não comprou: stop/alvo inválidos",
    "IGNORADA_CANCELADA_PELO_GESTOR": "Gestor cancelou após a simulação",
    "IGNORADA_SEM_CONFIRMACAO": "não comprou: sem confirmação",
    "IGNORADA_NOTA_ILEGIVEL": "nota ilegível",
    "IGNORADA_SEM_CAIXA": "sem caixa",
}


def _e(texto):
    return escape(str(texto if texto is not None else ""))


def _dolar(v):
    return "–" if v is None else f"US$ {v:,.2f}"


def _pct(v, casas=2):
    return "–" if v is None else f"{v * 100:+.{casas}f}%"


def _classe(v):
    if v is None:
        return ""
    return "pos" if v > 0 else ("neg" if v < 0 else "")


def _status(s):
    s = s or ""
    if s.startswith("SEM_DECISAO_VALIDA"):
        return "sem decisão válida (" + s.split(":", 1)[-1].strip() + ")"
    if s.startswith("ERRO"):
        return "erro: " + s
    return STATUS.get(s, s)


def _grafico(fases, series_mercado):
    """Patrimonio de cada fase e o SPY, base 100 no fechamento anterior a semana (SVG)."""
    linhas = []
    for slug, nome, pontos in ([(d["slug"], d["fase"], d.get("historico") or [])
                                for d in fases.values()]
                               + [("SPY", "S&P 500 (SPY)", series_mercado.get("SPY") or [])]):
        pontos = [(dia, v) for dia, v in pontos if v]
        if len(pontos) >= 2:
            base = pontos[0][1]
            linhas.append((slug, nome, [(dia, v / base * 100) for dia, v in pontos]))
    if not linhas:
        return '<p class="nota">Sem histórico suficiente para o gráfico.</p>'
    dias = sorted({dia for _, _, p in linhas for dia, _ in p})
    valores = [v for _, _, p in linhas for _, v in p]
    vmin, vmax = min(valores + [100.0]), max(valores + [100.0])
    folga = max(0.5, (vmax - vmin) * 0.15)
    vmin, vmax = vmin - folga, vmax + folga
    L, A, esq, dir_, topo, base_y = 680, 280, 56, 16, 16, 244

    def x(dia):
        i = dias.index(dia)
        return esq + (L - esq - dir_) * (i / max(1, len(dias) - 1))

    def y(v):
        return topo + (base_y - topo) * (1 - (v - vmin) / (vmax - vmin))

    partes = [f'<svg viewBox="0 0 {L} {A}" role="img" aria-label="Patrimônio na semana, base '
              '100" class="grafico">']
    passo = (vmax - vmin) / 4
    for k in range(5):
        v = vmin + passo * k
        partes.append(f'<line x1="{esq}" x2="{L - dir_}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
                      'class="grade"/>')
        partes.append(f'<text x="{esq - 8}" y="{y(v) + 4:.1f}" class="eixo" '
                      f'text-anchor="end">{v - 100:+.1f}%</text>')
    partes.append(f'<line x1="{esq}" x2="{L - dir_}" y1="{y(100):.1f}" y2="{y(100):.1f}" '
                  'class="zero"/>')
    for dia in dias:
        partes.append(f'<text x="{x(dia):.1f}" y="{A - 14}" class="eixo" text-anchor="middle">'
                      f'{dia[8:10]}/{dia[5:7]}</text>')
    for slug, nome, pontos in linhas:
        cor = CORES.get(slug, "var(--texto)")
        trac = ' stroke-dasharray="5 4"' if slug == "SPY" else ""
        pts = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in pontos)
        partes.append(f'<polyline points="{pts}" fill="none" stroke="{cor}" stroke-width="2.5"'
                      f'{trac}><title>{_e(nome)}</title></polyline>')
        dfim, vfim = pontos[-1]
        partes.append(f'<circle cx="{x(dfim):.1f}" cy="{y(vfim):.1f}" r="3.5" fill="{cor}"/>')
    partes.append("</svg>")
    legenda = "".join(f'<span><i style="background:{CORES.get(s, "var(--texto)")}"></i>'
                      f'{_e(n)}</span>' for s, n, _ in linhas)
    return "".join(partes) + f'<div class="legenda">{legenda}</div>'


def _tabela(cabecalho, linhas, classes=None):
    if not linhas:
        return ""
    h = "".join(f"<th>{_e(c)}</th>" for c in cabecalho)
    corpo = []
    for i, linha in enumerate(linhas):
        cl = (classes or [None] * len(linhas))[i]
        celulas = "".join(f"<td>{c}</td>" for c in linha)
        corpo.append(f'<tr{f" class={chr(34)}{cl}{chr(34)}" if cl else ""}>{celulas}</tr>')
    return (f'<div class="rolagem"><table><thead><tr>{h}</tr></thead><tbody>'
            f'{"".join(corpo)}</tbody></table></div>')


def _secao_fase(d, mercado):
    spy = mercado.get("SPY")
    rev = d.get("revisao") or {}
    partes = [f'<section class="fase" id="{_e(d["slug"])}">',
              f'<h2><span class="marca" style="background:{CORES.get(d["slug"])}"></span>'
              f'{_e(d["fase"])}</h2>',
              '<div class="numeros">'
              f'<div><b class="{_classe(d.get("retorno"))}">{_pct(d.get("retorno"))}</b>'
              '<span>retorno da semana</span></div>'
              f'<div><b>{_pct((d["retorno"] - spy) if (d.get("retorno") is not None and spy is not None) else None)}'
              '</b><span>diferença para o SPY</span></div>'
              f'<div><b class="{_classe(d.get("resultado_realizado"))}">'
              f'{_dolar(d.get("resultado_realizado"))}</b><span>resultado realizado</span></div>'
              f'<div><b>{_dolar(d.get("patrimonio_fim"))}</b><span>patrimônio no fim</span></div>'
              '</div>']

    # autoavaliacao
    partes.append("<h3>Autoavaliação dos agentes</h3>")
    if rev:
        partes.append(f'<p class="resumo">{_e(rev.get("resumo"))}</p>')
        cols = []
        for titulo, itens in (("O que funcionou", rev.get("acertos")),
                              ("O que não funcionou", rev.get("erros"))):
            li = "".join(f"<li>{_e(x)}</li>" for x in (itens or [])) or "<li>–</li>"
            cols.append(f"<div><h4>{titulo}</h4><ul>{li}</ul></div>")
        partes.append(f'<div class="duas">{"".join(cols)}</div>')
        if rev.get("licoes_anteriores"):
            partes.append(f'<p><b>Sobre as lições da semana anterior:</b> '
                          f'{_e(rev["licoes_anteriores"])}</p>')
    elif d.get("erro_ia"):
        partes.append(f'<p class="alerta">A autoavaliação não foi feita: {_e(d["erro_ia"])}</p>')
    else:
        partes.append('<p class="nota">Autoavaliação não pedida (--sem-ia).</p>')

    # licoes
    partes.append("<h3>Lições para a próxima semana</h3>")
    licoes = rev.get("licoes") or []
    if licoes:
        li = "".join(f"<li>{_e(x)}</li>" for x in licoes)
        partes.append(f'<ol class="licoes">{li}</ol>')
    elif rev:
        partes.append('<p class="nota">Os agentes não tiraram lição nesta semana (evidência '
                      'insuficiente).</p>')
    conf = rev.get("confianca")
    partes.append(f'<p class="nota">{_e(d.get("licao_status"))}'
                  + (f" · confiança dos agentes nas lições: {_e(conf)}" if conf else "") + "</p>")

    # operacoes
    partes.append("<h3>Operações fechadas na semana</h3>")
    if d.get("saidas"):
        linhas = [[_e(s["simbolo"]), _e(s.get("entrada_dia") or "?"), _dolar(s.get("entrada")),
                   _e(s["saida_dia"]), _dolar(s["saida"]), _e(s["motivo"]),
                   f'<span class="{_classe(s.get("resultado"))}">{_dolar(s.get("resultado"))} '
                   f'({_pct(s.get("resultado_pct"))})</span>'] for s in d["saidas"]]
        partes.append(_tabela(["Ação", "Compra", "Preço", "Saída", "Preço", "Motivo",
                               "Resultado"], linhas))
        partes.append(f'<p class="nota">{d.get("ganhos", 0)} com ganho, '
                      f'{d.get("perdas", 0)} com perda.</p>')
    else:
        partes.append('<p class="nota">Nenhuma.</p>')
    if d.get("compras"):
        partes.append("<h3>Compras feitas na semana</h3>")
        partes.append(_tabela(["Ação", "Dia", "Qtd.", "Preço"],
                              [[_e(c["simbolo"]), _e(c["dia"]), f'{c["qty"]:g}',
                                _dolar(c["preco"])] for c in d["compras"]]))
    partes.append("<h3>Posições abertas agora</h3>")
    if d.get("posicoes"):
        partes.append(_tabela(["Ação", "Qtd.", "Preço médio", "Preço atual", "Resultado"],
                              [[_e(p["simbolo"]), f'{p["qty"]:g}', _dolar(p["preco_medio"]),
                                _dolar(p.get("preco_atual")),
                                f'<span class="{_classe(p.get("lucro"))}">{_dolar(p.get("lucro"))}'
                                f' ({_pct(p.get("lucro_pct"))})</span>']
                               for p in d["posicoes"]]))
    else:
        partes.append('<p class="nota">Nenhuma.</p>')

    # decisoes
    partes.append("<details><summary>Decisões da semana (etapa da manhã) – "
                  f"{len(d.get('decisoes') or [])} linhas · {d.get('chamadas_gemini', 0)} "
                  "chamadas ao Gemini na semana</summary>")
    if d.get("decisoes"):
        partes.append(_tabela(["Dia", "Ação", "Nota", "O que o programa fez", "Stop", "Alvo"],
                              [[_e(x["dia"]), _e(x["simbolo"]), _e(x["nota"]),
                                _e(_status(x["status"])), _e(x["stop"] or "–"),
                                _e(x["alvo"] or "–")] for x in d["decisoes"]]))
    else:
        partes.append('<p class="nota">Nenhuma decisão no registro oficial nesta semana.</p>')
    partes.append("</details>")
    if d.get("reflexoes"):
        partes.append("<details><summary>Reflexões da memória oficial do TradingAgents "
                      f"({len(d['reflexoes'])})</summary><ul>")
        for r in d["reflexoes"]:
            partes.append(f"<li><b>{_e(r['decisao_dia'])} {_e(r['simbolo'])} {_e(r['nota'])}"
                          f"</b> – retorno {_e(r['retorno'])}, alfa {_e(r['alfa'])}: "
                          f"{_e(r['reflexao'])}</li>")
        partes.append("</ul></details>")
    if d.get("erros"):
        partes.append('<p class="alerta">Dados que faltaram: ' + _e("; ".join(d["erros"]))
                      + "</p>")
    partes.append("</section>")
    return "".join(partes)


CSS = """
:root{--fundo:#f6f5f2;--cartao:#fff;--texto:#1d1f23;--suave:#5e6470;--linha:#e3e1dc;
--pos:#1b7f4b;--neg:#b3261e;--c1:#3b6fd8;--c2:#d9822b;--c3:#2a9d8f;--cspy:#6b6f78;
--alerta:#fff4e5;--alerta-borda:#e8a33d}
@media (prefers-color-scheme:dark){:root{--fundo:#15171b;--cartao:#1e2127;--texto:#e8e9ec;
--suave:#a3a8b3;--linha:#30343c;--pos:#4cc38a;--neg:#ff7a70;--c1:#7aa2ff;--c2:#f2a35e;
--c3:#4fd1c0;--cspy:#9aa0aa;--alerta:#3a2e1a;--alerta-borda:#b07a28}}
*{box-sizing:border-box}
body{margin:0;background:var(--fundo);color:var(--texto);
font:15px/1.55 -apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 48px}
header h1{font-size:1.55rem;margin:0 0 4px}
header p{margin:0;color:var(--suave)}
section{background:var(--cartao);border:1px solid var(--linha);border-radius:12px;
padding:18px 20px;margin:18px 0}
h2{font-size:1.2rem;margin:0 0 12px;display:flex;align-items:center;gap:10px}
h3{font-size:1rem;margin:20px 0 8px}
h4{font-size:.92rem;margin:0 0 4px;color:var(--suave)}
.marca{width:12px;height:12px;border-radius:3px;display:inline-block}
.numeros{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.numeros div{border:1px solid var(--linha);border-radius:10px;padding:10px 12px}
.numeros b{display:block;font-size:1.25rem;font-variant-numeric:tabular-nums}
.numeros span{color:var(--suave);font-size:.85rem}
.pos{color:var(--pos)}.neg{color:var(--neg)}
.rolagem{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:.92rem}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--linha);white-space:nowrap}
th{color:var(--suave);font-weight:600}
.duas{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media (max-width:640px){.duas{grid-template-columns:1fr}}
ul,ol{margin:4px 0 0;padding-left:20px}
.licoes li{margin:4px 0}
.resumo{margin:0 0 10px}
.nota{color:var(--suave);font-size:.88rem;margin:6px 0}
.alerta{background:var(--alerta);border-left:4px solid var(--alerta-borda);padding:8px 12px;
border-radius:6px}
details{margin-top:14px}summary{cursor:pointer;color:var(--suave)}
.grafico{width:100%;height:auto;display:block}
.grafico .grade{stroke:var(--linha)}.grafico .zero{stroke:var(--suave);stroke-dasharray:2 3}
.grafico .eixo{fill:var(--suave);font-size:11px}
.legenda{display:flex;flex-wrap:wrap;gap:14px;font-size:.88rem;color:var(--suave);margin-top:6px}
.legenda i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
footer{color:var(--suave);font-size:.85rem}
a{color:var(--texto);text-decoration-color:var(--suave)}
"""


def gerar_html(fases, mercado, series_mercado, seg, fim, valida, modo, versao):
    """-> texto HTML completo do relatorio."""
    spy = mercado.get("SPY")
    linhas, classes = [], []
    for d in fases.values():
        dif = (d["retorno"] - spy) if (d.get("retorno") is not None and spy is not None) else None
        enviadas = sum(1 for x in d.get("decisoes") or [] if x["status"] == "ENVIADA")
        linhas.append([
            f'<span class="marca" style="background:{CORES.get(d["slug"])}"></span> '
            f'<a href="#{_e(d["slug"])}">{_e(d["fase"])}</a>',
            _dolar(d.get("patrimonio_inicio")), _dolar(d.get("patrimonio_fim")),
            f'<span class="{_classe(d.get("retorno"))}">{_pct(d.get("retorno"))}</span>',
            f'<span class="{_classe(dif)}">{_pct(dif)}</span>',
            f'{len(d.get("saidas") or [])} ({d.get("ganhos", 0)}✓ {d.get("perdas", 0)}✗)',
            f'<span class="{_classe(d.get("resultado_realizado"))}">'
            f'{_dolar(d.get("resultado_realizado"))}</span>',
            str(len(d.get("posicoes") or [])), str(enviadas), str(d.get("chamadas_gemini", 0))])
        classes.append(None)
    linhas.append(["S&amp;P 500 (SPY)", "–", "–",
                   f'<span class="{_classe(spy)}">{_pct(spy)}</span>', "–", "–", "–", "–", "–",
                   "–"])
    resumo = _tabela(["Fase", "Patrimônio antes", "Patrimônio fim", "Semana", "vs SPY",
                      "Operações fechadas", "Resultado realizado", "Posições abertas",
                      "Ordens enviadas", "Chamadas Gemini"], linhas, classes + [None])
    acoes = _tabela(["", *mercado.keys()],
                    [["Retorno na semana",
                      *[f'<span class="{_classe(v)}">{_pct(v)}</span>'
                        for v in mercado.values()]]]) if mercado else \
        '<p class="nota">Preços da semana indisponíveis.</p>'
    corpo = [
        "<header>",
        f"<h1>Relatório semanal do TCC</h1>",
        f"<p>Semana de {seg:%d/%m} a {fim:%d/%m/%Y} · revisão {_e(modo)} · gerado em "
        f"{datetime.now():%d/%m/%Y %H:%M} · lições valem a partir de {valida:%d/%m/%Y}</p>",
        "</header>",
        "<section><h2>Comparação das fases</h2>", resumo,
        "<h3>Patrimônio na semana (base 100 no fechamento anterior)</h3>",
        _grafico(fases, series_mercado), "<h3>As 7 ações e o índice na semana</h3>", acoes,
        "</section>",
        *[_secao_fase(d, mercado) for d in fases.values()],
        "<footer><p>Números calculados pelo código a partir das contas paper da Alpaca e dos "
        "registros (CSV) de cada fase; autoavaliação e lições escritas pelo mesmo modelo de "
        "cada fase (1 chamada por fase). As lições entram no prompt da fase a partir da "
        "segunda-feira seguinte e ficam registradas em cada análise. "
        f"Revisão {_e(versao)}.</p></footer>",
    ]
    return ("<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>Relatório semanal {seg:%d/%m/%Y}</title><style>{CSS}</style></head>"
            f"<body><main>{''.join(corpo)}</main></body></html>")

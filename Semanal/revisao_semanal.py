"""
REVISAO SEMANAL DO TCC (sabado de manha) - os agentes de cada fase avaliam os PROPRIOS
resultados da semana, escrevem as licoes para a semana seguinte e o programa gera um
relatorio em HTML para voce e para o TCC.

O que faz, para cada fase (Fase 1, Fase 2, Fase 3), sempre com a conta PAPER da propria
fase (chaves do .env da pasta da fase):
  1. junta os NUMEROS da semana (calculados pelo codigo, nao pelo modelo):
       - patrimonio no fim da semana anterior e no fim desta (historico da Alpaca);
       - retorno da semana contra o S&P 500 (SPY) e o retorno de cada uma das 7 acoes;
       - operacoes fechadas na semana (compra -> saida pelo stop, pelo alvo ou por venda),
         com o resultado em dolares; compras novas; posicoes abertas;
       - as decisoes da semana (CSV oficial da fase: nota, acao e o que aconteceu);
       - Fases 2 e 3: as reflexoes da memoria oficial do TradingAgents resolvidas na semana;
       - a licao da semana anterior (para os agentes dizerem se ela ajudou);
  2. pede ao MESMO modelo da fase (Gemini, 1 chamada por fase) uma autoavaliacao honesta:
     resumo, acertos, erros e de 0 a 4 licoes de PROCESSO para a semana seguinte;
  3. grava a licao em  <fase>\\memoria\\licao_semanal.md  (lida por licao_semanal.py de
     cada fase a partir da segunda-feira seguinte) e guarda tudo em  Semanal\\historico\\ ;
  4. gera o relatorio  TCC\\Relatorios\\relatorio_semana_AAAA-MM-DD.html .

COMO USAR (o agendamento roda sozinho no sabado as 10h):
    python revisao_semanal.py                  revisao oficial (relatorio + licoes)
    python revisao_semanal.py --ensaio         so o relatorio; NAO muda as licoes
    python revisao_semanal.py --semana 2026-10-26   escolhe a semana (a segunda-feira)
    python revisao_semanal.py --sem-ia         so os numeros, sem chamar o Gemini
    python revisao_semanal.py --fases 1 3      so estas fases

Nada aqui envia ordens: so LEITURAS da Alpaca. Licao sem resposta valida do modelo NAO e
gravada (a da semana anterior continua, e o relatorio avisa).
"""
import csv
import json
import re
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

PASTA = Path(__file__).resolve().parent
PASTA_TCC = PASTA.parent
VERSAO = "RS-v1"
SIMBOLOS = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA"]
REFERENCIA = "SPY"
MODELO_PADRAO = "gemini-3.5-flash-lite"
MAX_LICOES = 4
MAX_CARACTERES_LICAO = 400

for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

FASES = {
    "1": {"nome": "Fase 1", "slug": "fase1", "idioma": "pt",
          "log": "decisions_log_fase1.csv", "log_noite": "decisions_log_fase1_noite.csv",
          "memoria_oficial": False,
          "descricao": "um unico agente de IA com um prompt basico, que recebe so precos e "
                       "volumes das 7 acoes e decide BUY, SELL ou HOLD para cada uma"},
    "2": {"nome": "Fase 2", "slug": "fase2", "idioma": "en",
          "log": "decisions_log_fase2.csv", "log_noite": "decisions_log_fase2_noite.csv",
          "memoria_oficial": True,
          "descricao": "a equipe multiagente oficial do TradingAgents (4 analistas, debate "
                       "Bull/Bear, Gerente de Pesquisa, Trader, debate de risco e Gestor)"},
    "3": {"nome": "Fase 3", "slug": "fase3", "idioma": "en",
          "log": "decisions_log_fase3.csv", "log_noite": "decisions_log_fase3_noite.csv",
          "memoria_oficial": True,
          "descricao": "a mesma equipe da Fase 2 com a camada academica (ficha com 5 temas de "
                       "pesquisa publicada, painel quantitativo, simulacao de Monte Carlo e "
                       "confirmacao do Gestor antes de cada compra)"},
}

try:
    from zoneinfo import ZoneInfo
    NOVA_YORK = ZoneInfo("America/New_York")
except Exception:  # noqa: BLE001
    import pytz
    NOVA_YORK = pytz.timezone("America/New_York")


# =============================================================== utilitarios
def agora_ny():
    return datetime.now(timezone.utc).astimezone(NOVA_YORK)


def dia_ny(momento):
    """datetime (com fuso) -> date em Nova York."""
    if momento is None:
        return None
    if isinstance(momento, str):
        momento = datetime.fromisoformat(momento.replace("Z", "+00:00"))
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(NOVA_YORK).date()


def semana_alvo(hoje, segunda=None):
    """
    -> (segunda, sexta, fim, valida_desde). No sabado/domingo: a semana que acabou. Num dia
    util (ensaio): a semana corrente ate hoje. valida_desde = segunda seguinte.
    """
    seg = segunda or (hoje - timedelta(days=hoje.weekday()))
    sex = seg + timedelta(days=4)
    return seg, sex, min(sex, hoje), seg + timedelta(days=7)


def _num(valor):
    try:
        if valor in (None, ""):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _txt(valor):
    return str(getattr(valor, "value", valor) if valor is not None else "")


def ler_env(arquivo):
    """Le o .env da fase SEM mexer nas variaveis do programa (cada fase tem as suas chaves)."""
    try:
        from dotenv import dotenv_values
        return {k: (v or "").strip() for k, v in dotenv_values(arquivo).items()}
    except ImportError:
        valores = {}
        for linha in Path(arquivo).read_text(encoding="utf-8-sig").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                k, v = linha.split("=", 1)
                valores[k.strip()] = v.strip().strip('"').strip("'")
        return valores


# ============================================================ fonte: Alpaca
class FonteAlpaca:
    """So LEITURAS da conta PAPER de uma fase. (Nos testes entra uma fonte de mentira.)"""

    def __init__(self, chave, segredo):
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.trading.client import TradingClient
        self.trading = TradingClient(chave, segredo, paper=True)      # sempre PAPER
        self.dados = StockHistoricalDataClient(chave, segredo)

    @staticmethod
    def _tentar(funcao, tentativas=3, espera=3.0):
        for n in range(1, tentativas + 1):
            try:
                return funcao()
            except Exception:  # noqa: BLE001
                if n == tentativas:
                    raise
                time.sleep(espera)

    def conta(self):
        c = self._tentar(self.trading.get_account)
        return {"numero": _txt(c.account_number), "patrimonio": float(c.equity),
                "caixa": float(c.cash)}

    def historico(self):
        """[(date NY, patrimonio no fechamento)] do ultimo mes."""
        from alpaca.trading.requests import GetPortfolioHistoryRequest
        h = self._tentar(lambda: self.trading.get_portfolio_history(
            GetPortfolioHistoryRequest(period="1M", timeframe="1D")))
        pontos = []
        for ts, eq in zip(h.timestamp or [], h.equity or []):
            if eq is None:
                continue
            pontos.append((datetime.fromtimestamp(int(ts), tz=timezone.utc)
                           .astimezone(NOVA_YORK).date(), float(eq)))
        return pontos

    def ordens(self, desde):
        """Ordens FECHADAS desde `desde` (date), com as pernas das ordens bracket."""
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest
        pedido = GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=500, nested=True,
                                  after=datetime(desde.year, desde.month, desde.day,
                                                 tzinfo=timezone.utc))
        saida = []

        def guardar(o, pai=None):
            saida.append({
                "id": str(o.id), "pai": pai, "simbolo": o.symbol, "lado": _txt(o.side).lower(),
                "tipo": _txt(o.order_type or o.type).lower(),
                "classe": _txt(o.order_class).lower(), "status": _txt(o.status).lower(),
                "qty": _num(o.filled_qty) or 0.0, "preco": _num(o.filled_avg_price),
                "quando": o.filled_at.isoformat() if o.filled_at else None})
            for perna in (o.legs or []):
                guardar(perna, str(o.id))
        for o in self._tentar(lambda: self.trading.get_orders(filter=pedido)):
            guardar(o)
        return saida

    def posicoes(self):
        out = []
        for p in self._tentar(self.trading.get_all_positions):
            out.append({"simbolo": p.symbol, "qty": float(p.qty),
                        "preco_medio": float(p.avg_entry_price),
                        "preco_atual": _num(p.current_price),
                        "lucro": _num(p.unrealized_pl), "lucro_pct": _num(p.unrealized_plpc)})
        return out

    def fechamentos(self, simbolos, inicio, fim):
        """{simbolo: [(date, fechamento)]} diario (feed IEX, o do plano gratuito)."""
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        pedido = StockBarsRequest(symbol_or_symbols=list(simbolos), timeframe=TimeFrame.Day,
                                  start=datetime(inicio.year, inicio.month, inicio.day,
                                                 tzinfo=timezone.utc),
                                  end=datetime(fim.year, fim.month, fim.day, 23, 59,
                                               tzinfo=timezone.utc),
                                  feed=DataFeed.IEX)
        barras = self._tentar(lambda: self.dados.get_stock_bars(pedido))
        dados = getattr(barras, "data", {}) or {}
        return {s: [(dia_ny(b.timestamp), float(b.close)) for b in dados.get(s, [])]
                for s in simbolos}


# =========================================================== calculos (puros)
def retorno_semana(pontos, seg, fim):
    """Valor no ultimo dia ANTES de `seg` e no ultimo dia ate `fim`. -> (ini, fimv, pct)."""
    antes = [v for d, v in sorted(pontos) if d < seg]
    ate = [v for d, v in sorted(pontos) if d <= fim]
    if not antes or not ate or not antes[-1]:
        return None, (ate[-1] if ate else None), None
    return antes[-1], ate[-1], ate[-1] / antes[-1] - 1


def operacoes(ordens, seg, fim):
    """
    A partir das ordens executadas: compras da semana e SAIDAS da semana (com motivo e
    resultado). Motivo da saida: perna stop = 'stop'; perna limit = 'alvo'; venda a
    mercado = 'venda (nota de saida)'. Preco de entrada = ultima compra do mesmo ativo
    antes da saida.
    """
    executadas = [dict(o) for o in ordens if o.get("quando") and o.get("preco") and o.get("qty")]
    for o in executadas:
        momento = datetime.fromisoformat(str(o["quando"]).replace("Z", "+00:00"))
        o["momento"] = momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)
        o["dia"] = o["momento"].astimezone(NOVA_YORK).date()
    executadas.sort(key=lambda o: o["momento"])
    compras = [o for o in executadas if o["lado"] == "buy"]
    compras_semana = [{"simbolo": o["simbolo"], "dia": o["dia"].isoformat(), "qty": o["qty"],
                       "preco": o["preco"]} for o in compras if seg <= o["dia"] <= fim]
    saidas = []
    for o in executadas:
        if o["lado"] != "sell" or not (seg <= o["dia"] <= fim):
            continue
        if o.get("pai") and "stop" in o["tipo"]:
            motivo = "stop"
        elif o.get("pai") and "limit" in o["tipo"]:
            motivo = "alvo"
        else:
            motivo = "venda (nota de saida)"
        anteriores = [c for c in compras if c["simbolo"] == o["simbolo"]
                      and c["momento"] <= o["momento"]]
        entrada = anteriores[-1] if anteriores else None
        resultado = ((o["preco"] - entrada["preco"]) * o["qty"]) if entrada else None
        saidas.append({
            "simbolo": o["simbolo"], "motivo": motivo, "qty": o["qty"],
            "entrada_dia": entrada["dia"].isoformat() if entrada else None,
            "entrada": entrada["preco"] if entrada else None,
            "saida_dia": o["dia"].isoformat(), "saida": o["preco"],
            "resultado": resultado,
            "resultado_pct": (o["preco"] / entrada["preco"] - 1) if entrada else None})
    return compras_semana, saidas


def ler_csv(caminho):
    try:
        with open(caminho, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def decisoes_da_semana(pasta_fase, cfg, seg, fim):
    """Linhas do CSV oficial (etapa da manha, ENVIO) e o uso do Gemini da semana."""
    linhas = [x for x in ler_csv(pasta_fase / cfg["log"])
              if seg.isoformat() <= (x.get("analysis_date") or "") <= fim.isoformat()]
    noite = [x for x in ler_csv(pasta_fase / cfg["log_noite"])
             if seg.isoformat() <= (x.get("analysis_date") or "")[:10] <= fim.isoformat()]
    # a noite de sexta tem data de sexta; a de domingo nao existe
    decisoes = [{"dia": x.get("analysis_date"), "simbolo": x.get("symbol"),
                 "nota": x.get("rating") or x.get("action"), "acao": x.get("action"),
                 "status": x.get("order_status"), "stop": _num(x.get("stop_loss")),
                 "alvo": _num(x.get("take_profit")), "qty": _num(x.get("qty_ordered")) or 0,
                 "checagem": x.get("morning_check", ""),
                 "motivo": (x.get("reasoning") or "")[:300]} for x in linhas]
    status = {}
    for d in decisoes:
        status[d["status"]] = status.get(d["status"], 0) + 1
    chamadas = sum(int(_num(x.get("llm_calls")) or 0) for x in linhas + noite)
    return {"decisoes": decisoes, "status": status, "chamadas_gemini": chamadas,
            "dias": sorted({d["dia"] for d in decisoes if d["dia"]})}


_TAG = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) \| ([^|\]]+) \| ([^|\]]+) \| ([^|\]]+) \| "
                  r"([^|\]]+) \| (\d+)d(?: \| resolved:(\d{4}-\d{2}-\d{2}))?\]$")


def reflexoes_oficiais(arquivo, seg, fim):
    """Reflexoes da memoria oficial do TradingAgents (decisoes ja resolvidas) da semana."""
    try:
        texto = Path(arquivo).read_text(encoding="utf-8")
    except OSError:
        return []
    saida = []
    for bloco in texto.split("<!-- ENTRY_END -->"):
        bloco = bloco.strip()
        if not bloco:
            continue
        m = _TAG.match(bloco.splitlines()[0].strip())
        if not m:
            continue
        dia, ativo, nota, bruto, alfa, dias, resolvido = m.groups()
        quando = resolvido or dia
        if not (seg.isoformat() <= quando <= fim.isoformat()):
            continue
        refl = bloco.split("REFLECTION:", 1)[1].strip() if "REFLECTION:" in bloco else ""
        saida.append({"decisao_dia": dia, "simbolo": ativo.strip(), "nota": nota.strip(),
                      "retorno": bruto.strip(), "alfa": alfa.strip(), "dias": int(dias),
                      "resolvido": quando, "reflexao": " ".join(refl.split())[:600]})
    return saida


def licao_anterior(pasta_fase):
    try:
        texto = (pasta_fase / "memoria" / "licao_semanal.md").read_text(encoding="utf-8-sig")
    except OSError:
        return None
    return texto.split("\n---\n", 1)[1].strip() if "\n---\n" in texto else None


# ====================================================== coleta de uma fase
def coletar_fase(chave_fase, pasta_fase, fonte, seg, fim, conta_esperada=""):
    """Todos os numeros da semana de uma fase. Nunca levanta excecao: erros vao em 'erros'."""
    cfg = FASES[chave_fase]
    d = {"fase": cfg["nome"], "slug": cfg["slug"], "erros": [], "conta": None,
         "patrimonio_inicio": None, "patrimonio_fim": None, "retorno": None,
         "historico": [], "compras": [], "saidas": [], "posicoes": [],
         "decisoes": [], "status": {}, "chamadas_gemini": 0, "reflexoes": [],
         "licao_anterior": licao_anterior(pasta_fase)}
    try:
        d["conta"] = fonte.conta()
        if conta_esperada and d["conta"]["numero"] != conta_esperada:
            d["erros"].append(f"a conta das chaves ({d['conta']['numero']}) nao e a esperada "
                              f"({conta_esperada}): numeros da Alpaca IGNORADOS")
            d["conta"] = None
    except Exception as erro:  # noqa: BLE001
        d["erros"].append(f"conta Alpaca: {type(erro).__name__}: {str(erro)[:150]}")
    if d["conta"] is not None:
        for nome, tarefa in (
                ("historico", lambda: fonte.historico()),
                ("ordens", lambda: fonte.ordens(seg - timedelta(days=45))),
                ("posicoes", lambda: fonte.posicoes())):
            try:
                valor = tarefa()
            except Exception as erro:  # noqa: BLE001
                d["erros"].append(f"{nome}: {type(erro).__name__}: {str(erro)[:150]}")
                continue
            if nome == "historico":
                d["historico"] = [(dd.isoformat(), v) for dd, v in valor
                                  if seg - timedelta(days=7) <= dd <= fim]
                d["patrimonio_inicio"], d["patrimonio_fim"], d["retorno"] = \
                    retorno_semana(valor, seg, fim)
            elif nome == "ordens":
                d["compras"], d["saidas"] = operacoes(valor, seg, fim)
            else:
                d["posicoes"] = valor
        if d["patrimonio_fim"] is None:
            d["patrimonio_fim"] = d["conta"]["patrimonio"]
    sem = decisoes_da_semana(pasta_fase, cfg, seg, fim)
    d.update(decisoes=sem["decisoes"], status=sem["status"],
             chamadas_gemini=sem["chamadas_gemini"], dias_com_decisao=sem["dias"])
    if cfg["memoria_oficial"]:
        d["reflexoes"] = reflexoes_oficiais(pasta_fase / "memoria" / "trading_memory.md",
                                            seg, fim)
    realizados = [s["resultado"] for s in d["saidas"] if s["resultado"] is not None]
    d["resultado_realizado"] = sum(realizados) if realizados else 0.0
    d["ganhos"] = sum(1 for x in realizados if x > 0)
    d["perdas"] = sum(1 for x in realizados if x <= 0)
    return d


def mercado_da_semana(fonte, seg, fim):
    """Retorno da semana do SPY e das 7 acoes. -> ({simbolo: pct}, {simbolo: [(dia, v)]})"""
    fechamentos = fonte.fechamentos([REFERENCIA] + SIMBOLOS, seg - timedelta(days=10), fim)
    retornos = {}
    for s, pontos in fechamentos.items():
        retornos[s] = retorno_semana(pontos, seg, fim)[2]
    return retornos, {s: [(d.isoformat(), v) for d, v in p if seg - timedelta(days=7) <= d <= fim]
                      for s, p in fechamentos.items()}


# ========================================================= autoavaliacao (IA)
try:
    from pydantic import BaseModel, Field

    class Revisao(BaseModel):
        """Resposta estruturada pedida ao modelo de cada fase."""
        resumo: str = Field(description="4 a 7 frases, em portugues do Brasil: o que aconteceu "
                                        "na semana, com os numeros dados.")
        acertos: list[str] = Field(default_factory=list, description="0 a 3 itens, em portugues.")
        erros: list[str] = Field(default_factory=list, description="0 a 3 itens, em portugues.")
        licoes_anteriores: str = Field(default="", description="1 ou 2 frases, em portugues: "
                                       "as licoes da semana anterior ajudaram ou nao? Vazio "
                                       "se nao houve licao anterior.")
        licoes: list[str] = Field(default_factory=list, description="0 a 4 licoes de PROCESSO "
                                  "para a semana seguinte, no idioma pedido.")
        confianca: Literal["baixa", "media", "alta"] = Field(
            description="Confianca nas licoes, dado o tamanho da amostra.")
except ImportError:  # pragma: no cover
    Revisao = None


def _dolar(v):
    return "n/d" if v is None else f"US$ {v:,.2f}"


def _pct(v, casas=2):
    return "n/d" if v is None else f"{v * 100:+.{casas}f}%"


def texto_dos_fatos(d, mercado, seg, fim):
    """Os numeros da semana em texto (portugues) para o modelo. Calculado pelo codigo."""
    l = [f"SEMANA: {seg:%d/%m/%Y} a {fim:%d/%m/%Y} (pregoes com decisao registrada: "
         f"{', '.join(d.get('dias_com_decisao') or []) or 'nenhum'}).",
         f"Patrimonio da conta (paper): {_dolar(d['patrimonio_inicio'])} no fim da semana "
         f"anterior -> {_dolar(d['patrimonio_fim'])} no fim desta; retorno da semana "
         f"{_pct(d['retorno'])}. S&P 500 (SPY) na semana: {_pct(mercado.get(REFERENCIA))}.",
         "Retorno de cada acao na semana: " + "; ".join(
             f"{s} {_pct(mercado.get(s))}" for s in SIMBOLOS) + "."]
    if d["saidas"]:
        l.append("OPERACOES FECHADAS NA SEMANA:")
        for s in d["saidas"]:
            l.append(f"- {s['simbolo']}: comprada em {s['entrada_dia'] or '?'} a "
                     f"{_dolar(s['entrada'])}, saiu em {s['saida_dia']} a {_dolar(s['saida'])} "
                     f"pelo motivo '{s['motivo']}' ({s['qty']:g} acoes): resultado "
                     f"{_dolar(s['resultado'])} ({_pct(s['resultado_pct'])}).")
    else:
        l.append("OPERACOES FECHADAS NA SEMANA: nenhuma.")
    l.append("COMPRAS FEITAS NA SEMANA: " + ("; ".join(
        f"{c['simbolo']} em {c['dia']} ({c['qty']:g} a {_dolar(c['preco'])})"
        for c in d["compras"]) or "nenhuma") + ".")
    l.append("POSICOES ABERTAS AGORA: " + ("; ".join(
        f"{p['simbolo']} {p['qty']:g} acoes, preco medio {_dolar(p['preco_medio'])}, "
        f"resultado {_pct(p['lucro_pct'])}" for p in d["posicoes"]) or "nenhuma") + ".")
    l.append("DECISOES DA SEMANA (etapa da manha, a que vale para as ordens): "
             "dia | acao | nota | o que o programa fez | stop | alvo | motivo resumido")
    for x in d["decisoes"]:
        l.append(f"- {x['dia']} | {x['simbolo']} | {x['nota']} | {x['status']} | "
                 f"{x['stop'] or '-'} | {x['alvo'] or '-'} | {x['motivo'][:200]}")
    if not d["decisoes"]:
        l.append("- (nenhuma decisao registrada no CSV oficial nesta semana)")
    if d["reflexoes"]:
        l.append("REFLEXOES DA MEMORIA OFICIAL (decisoes de dias anteriores avaliadas pelo "
                 "proprio TradingAgents depois de alguns pregoes):")
        for r in d["reflexoes"]:
            l.append(f"- {r['decisao_dia']} {r['simbolo']} {r['nota']}: retorno {r['retorno']}, "
                     f"alfa vs SPY {r['alfa']} em {r['dias']} pregoes. {r['reflexao'][:400]}")
    if d["erros"]:
        l.append("DADOS QUE FALTARAM (nao invente estes valores): " + "; ".join(d["erros"]))
    return "\n".join(l)


def montar_pedido(chave_fase, d, mercado, seg, fim):
    cfg = FASES[chave_fase]
    idioma = "ingles" if cfg["idioma"] == "en" else "portugues do Brasil"
    sistema = (
        f"Voce e a {cfg['nome']} de um experimento academico (TCC) de swing trade com IA, numa "
        f"conta de simulacao (paper) da Alpaca: {cfg['descricao']}. Regras do experimento, "
        "que nao mudam: 7 acoes (as 7 Magnificas), operacoes de 2 a 5 pregoes, cada compra de "
        "cerca de US$ 1.000 com stop-loss e preco-alvo obrigatorios, analise depois do "
        "fechamento e ordens antes da abertura. A IA decide tudo.\n\n"
        "Hoje e sabado. Revise com honestidade e sem defender as suas decisoes os SEUS "
        "resultados reais desta semana, usando SO os numeros fornecidos (calculados pelo "
        "codigo; nao recalcule nem invente numeros).\n"
        "Regras da revisao:\n"
        "1. Uma semana e uma amostra pequena: separe RESULTADO de PROCESSO. Um prejuizo pode "
        "ter sido azar com uma boa decisao; um lucro pode ter sido sorte. Julgue cada decisao "
        "pela informacao que existia quando ela foi tomada.\n"
        "2. Compare com o mercado: retorno da conta contra o SPY e contra as proprias acoes "
        "(por exemplo, uma acao que voce manteve fora e que subiu muito, ou uma compra que "
        "caiu mais que o mercado).\n"
        f"3. Licoes: de 0 a {MAX_LICOES}, cada uma UMA frase curta (ate 35 palavras) sobre "
        "PROCESSO (como ler a evidencia, risco de resultado trimestral, onde por o stop e o "
        "alvo, quando manter ou sair...), com a evidencia da semana entre parenteses. Nunca "
        "uma regra fixa do tipo 'nunca compre X' ou 'sempre venda Y', e nada que contrarie "
        "as regras do experimento" + (" ou a ficha academica" if chave_fase == "3" else "")
        + ". Se a evidencia da semana for fraca demais, devolva a lista de licoes vazia e "
        "diga isso no resumo.\n"
        "4. Se houver licoes da semana anterior, diga se ajudaram, atrapalharam ou nao se "
        "aplicaram.\n"
        f"5. Escreva resumo, acertos, erros e licoes_anteriores em portugues do Brasil, e as "
        f"licoes em {idioma} (elas vao para o prompt da semana seguinte)."
    )
    usuario = (f"NUMEROS DA SEMANA - {cfg['nome']}\n\n" + texto_dos_fatos(d, mercado, seg, fim)
               + "\n\nLICOES DA SEMANA ANTERIOR (que estavam no seu prompt): "
               + (d["licao_anterior"] or "nenhuma (primeira revisao)") + "\n\n"
               "Responda no formato pedido.")
    return sistema, usuario


def criar_chamador(chave_api, modelo, esperas=(15, 45)):
    """chamar(sistema, usuario) -> (Revisao, uso). Mesmo SDK da Fase 1 (google-genai)."""
    from google import genai
    from google.genai import types

    cliente = genai.Client(api_key=chave_api, http_options=types.HttpOptions(timeout=600_000))

    def chamar(sistema, usuario):
        config = types.GenerateContentConfig(system_instruction=sistema,
                                             response_mime_type="application/json",
                                             response_schema=Revisao)
        ultimo = None
        for n in range(len(esperas) + 1):
            try:
                r = cliente.models.generate_content(model=modelo, contents=usuario,
                                                    config=config)
                rev = getattr(r, "parsed", None)
                if not isinstance(rev, Revisao):
                    rev = Revisao.model_validate(json.loads(r.text or "{}"))
                meta = getattr(r, "usage_metadata", None)
                uso = {"chamadas": n + 1,
                       "tokens_entrada": int(getattr(meta, "prompt_token_count", 0) or 0),
                       "tokens_saida": int(getattr(meta, "candidates_token_count", 0) or 0)
                       + int(getattr(meta, "thoughts_token_count", 0) or 0),
                       "modelo_versao": str(getattr(r, "model_version", "") or "")}
                return rev, uso
            except Exception as erro:  # noqa: BLE001
                ultimo = erro
                if n < len(esperas):
                    time.sleep(esperas[n])
        raise ultimo

    return chamar


def limpar_licoes(licoes):
    saida = []
    for x in licoes or []:
        x = " ".join(str(x).split()).lstrip("-• ").strip()
        if x:
            saida.append(x[:MAX_CARACTERES_LICAO])
    return saida[:MAX_LICOES]


# ======================================================== licao e arquivos
def gravar_licao(pasta_fase, cfg, licoes, seg, fim, valida_desde, historico):
    """
    Grava  memoria\\licao_semanal.md  da fase (formato lido por licao_semanal.py). Sem
    licoes: a licao anterior SAI (vai para o historico) e a fase fica sem licao.
    -> texto gravado ('' se ficou sem licao)
    """
    destino = pasta_fase / "memoria" / "licao_semanal.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        historico.mkdir(parents=True, exist_ok=True)
        shutil.copy2(destino, historico / f"licao_anterior_{cfg['slug']}_{seg.isoformat()}.md")
    if not licoes:
        if destino.exists():
            destino.unlink()
        return ""
    corpo = "\n".join(f"- {x}" for x in licoes)
    texto = (f"SEMANA: {seg.isoformat()} a {fim.isoformat()}\nVALIDA_DESDE: "
             f"{valida_desde.isoformat()}\nIDIOMA: {cfg['idioma']}\nREVISAO: {VERSAO}\n---\n"
             f"{corpo}\n")
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_text(texto, encoding="utf-8")
    temporario.replace(destino)
    return corpo


def registrar(linha, arquivo_log):
    texto = f"{datetime.now():%d/%m/%Y %H:%M:%S}  {linha}"
    print(texto)
    try:
        arquivo_log.parent.mkdir(parents=True, exist_ok=True)
        with open(arquivo_log, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    except OSError:
        pass


# ===================================================================== main
def ler_argumentos(argv):
    ops = {"ensaio": False, "sem_ia": False, "semana": None, "fases": list(FASES)}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--ensaio":
            ops["ensaio"] = True
        elif a == "--sem-ia":
            ops["sem_ia"] = True
        elif a == "--semana" and i + 1 < len(argv):
            ops["semana"] = date.fromisoformat(argv[i + 1])
            i += 1
        elif a == "--fases":
            ops["fases"] = []
            while i + 1 < len(argv) and argv[i + 1] in FASES:
                ops["fases"].append(argv[i + 1])
                i += 1
        else:
            raise ValueError(f"opcao desconhecida: {a}")
        i += 1
    if ops["semana"] and ops["semana"].weekday() != 0:
        raise ValueError("--semana precisa ser uma segunda-feira (AAAA-MM-DD)")
    return ops


def main(argv=None, pasta_tcc=None, criar_fonte=None, criar_ia=None, hoje=None):
    """
    criar_fonte(env) -> fonte (FonteAlpaca); criar_ia(chave, modelo) -> chamar(sistema,
    usuario). Os dois sao trocados nos testes.
    """
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        ops = ler_argumentos(argv)
    except ValueError as erro:
        print(f"ERRO: {erro}")
        return 2
    base = Path(pasta_tcc) if pasta_tcc else PASTA_TCC
    criar_fonte = criar_fonte or (lambda env: FonteAlpaca(env["ALPACA_API_KEY"],
                                                          env["ALPACA_SECRET_KEY"]))
    criar_ia = criar_ia or criar_chamador
    hoje = hoje or agora_ny().date()
    seg, sex, fim, valida = semana_alvo(hoje, ops["semana"])
    log = base / "Agendamento" / "logs" / "semanal.txt"
    pasta_hist = base / "Semanal" / "historico"
    modo = "ENSAIO (licoes NAO sao gravadas)" if ops["ensaio"] else "OFICIAL"
    registrar("=" * 70, log)
    registrar(f"REVISAO SEMANAL {VERSAO} - {modo} - semana {seg:%d/%m} a {fim:%d/%m/%Y}", log)

    resultados, mercado, series_mercado = {}, {}, {}
    for chave in ops["fases"]:
        cfg = FASES[chave]
        pasta_fase = base / cfg["nome"]
        env = ler_env(pasta_fase / ".env") if (pasta_fase / ".env").exists() else {}
        if not env.get("ALPACA_API_KEY") or not env.get("ALPACA_SECRET_KEY"):
            d = coletar_fase(chave, pasta_fase, _FonteVazia("sem chaves da Alpaca no .env"),
                             seg, fim)
        else:
            try:
                fonte = criar_fonte(env)
            except Exception as erro:  # noqa: BLE001
                fonte = _FonteVazia(f"{type(erro).__name__}: {str(erro)[:150]}")
            d = coletar_fase(chave, pasta_fase, fonte, seg, fim,
                             env.get("ALPACA_CONTA_ESPERADA", ""))
            if not mercado and not isinstance(fonte, _FonteVazia):
                try:
                    mercado, series_mercado = mercado_da_semana(fonte, seg, fim)
                except Exception as erro:  # noqa: BLE001
                    d["erros"].append(f"precos da semana: {type(erro).__name__}")
        d["modelo"] = (env.get("MODELO_GEMINI") or MODELO_PADRAO).strip()
        d["revisao"], d["uso_ia"], d["erro_ia"] = None, None, ""
        resultados[chave] = (d, env)
        registrar(f"{cfg['nome']}: dados coletados (retorno {_pct(d['retorno'])}, "
                  f"{len(d['saidas'])} saida(s), {len(d['decisoes'])} decisao(oes))"
                  + (f" | faltou: {'; '.join(d['erros'])}" if d["erros"] else ""), log)

    codigo = 0
    for chave, (d, env) in resultados.items():
        cfg = FASES[chave]
        if not ops["sem_ia"]:
            sistema, usuario = montar_pedido(chave, d, mercado, seg, fim)
            d["pedido"] = {"sistema": sistema, "usuario": usuario}
            if not env.get("GOOGLE_API_KEY"):
                d["erro_ia"] = "sem GOOGLE_API_KEY no .env da fase"
            else:
                try:
                    rev, uso = criar_ia(env["GOOGLE_API_KEY"], d["modelo"])(sistema, usuario)
                    d["revisao"] = rev.model_dump() if hasattr(rev, "model_dump") else dict(rev)
                    d["revisao"]["licoes"] = limpar_licoes(d["revisao"].get("licoes"))
                    d["uso_ia"] = uso
                except Exception as erro:  # noqa: BLE001
                    d["erro_ia"] = f"{type(erro).__name__}: {str(erro)[:200]}"
            if d["erro_ia"]:
                codigo = 1
        d["licao_gravada"], d["licao_status"] = None, ""
        if ops["ensaio"] or ops["sem_ia"]:
            d["licao_status"] = "ensaio: lição NÃO gravada (a atual continua valendo)"
        elif d["revisao"] is None:
            d["licao_status"] = ("sem autoavaliação válida: lição NÃO atualizada (a anterior, "
                                 "se houver, continua valendo)")
        else:
            try:
                corpo = gravar_licao(base / cfg["nome"], cfg, d["revisao"]["licoes"], seg, fim,
                                     valida, pasta_hist)
                d["licao_gravada"] = corpo
                d["licao_status"] = (f"lição gravada: vale a partir de {valida:%d/%m/%Y}"
                                     if corpo else "nenhuma lição nesta semana: a fase fica "
                                     "sem lição a partir de " + f"{valida:%d/%m/%Y}")
            except OSError as erro:
                d["licao_status"] = f"ERRO ao gravar a lição: {erro}"
                codigo = 1
        registrar(f"{cfg['nome']}: autoavaliacao "
                  + ("pulada (--sem-ia)" if ops["sem_ia"] else
                     ("OK" if d["revisao"] else f"FALHOU ({d['erro_ia']})"))
                  + f" | {d['licao_status']}", log)
        try:
            pasta_hist.mkdir(parents=True, exist_ok=True)
            arquivo = pasta_hist / (f"{seg.isoformat()}_{cfg['slug']}"
                                    + ("_ensaio" if ops["ensaio"] else "") + ".json")
            arquivo.write_text(json.dumps(
                {"versao": VERSAO, "modo": modo, "semana": [seg.isoformat(), fim.isoformat()],
                 "valida_desde": valida.isoformat(), "gerado_em": datetime.now().isoformat(),
                 "mercado": mercado, "dados": d}, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8")
        except OSError:
            pass

    from relatorio_html import gerar_html
    pasta_rel = base / "Relatorios"
    pasta_rel.mkdir(parents=True, exist_ok=True)
    nome = f"relatorio_semana_{seg.isoformat()}" + ("_ensaio" if ops["ensaio"] else "") + ".html"
    html = gerar_html({chave: d for chave, (d, _) in resultados.items()}, mercado,
                      series_mercado, seg, fim, valida, modo, VERSAO)
    (pasta_rel / nome).write_text(html, encoding="utf-8")
    registrar(f"Relatorio: {pasta_rel / nome}", log)
    registrar(f"Concluido (codigo {codigo}).", log)
    return codigo


class _FonteVazia:
    """Fonte que falha em tudo (sem chaves ou sem conexao): a fase sai so com o CSV."""

    def __init__(self, motivo):
        self.motivo = motivo

    def conta(self):
        raise RuntimeError(self.motivo)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as _erro:  # noqa: BLE001  (com pythonw nao ha janela: o erro vai pro log)
        registrar(f"ERRO inesperado: {type(_erro).__name__}: {str(_erro)[:300]}",
                  PASTA_TCC / "Agendamento" / "logs" / "semanal.txt")
        sys.exit(3)

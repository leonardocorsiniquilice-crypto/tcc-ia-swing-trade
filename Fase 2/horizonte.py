"""
FASE 2 - HORIZONTE DO SWING TRADE (alinhado com as Fases 1 e 3 em 29/10/2026).

O TradingAgents original nao sabe que o experimento e de swing trade: o formulario do
Gestor traz "3-6 months" como exemplo de prazo, e o modelo repetia esse exemplo. Para que
as tres fases trabalhem no MESMO horizonte (2 a 5 pregoes), um bloco curto entra no texto
de contexto que o codigo oficial entrega aos 12 agentes (o mesmo caminho da licao semanal
e da ficha da Fase 3). As frases do horizonte sao as MESMAS da ficha da Fase 3 (F3-v3),
para que a unica diferenca entre as Fases 2 e 3 continue sendo o material academico.

Intervencao fora do fluxo oficial: registrada no JSON (versao do bloco e texto) e deve
ser descrita no TCC. Sem rede, sem modelo.
"""
VERSAO = "H2-v1"
HORIZONTE = 5          # pregoes

TEXTO_FIXO = (
    "TRADING HORIZON OF THIS EXPERIMENT (version H2-v1)\n"
    "This team trades the stock as a SWING TRADE: a position is held for 2 to 5 trading "
    "days (at most about one week). When an open position reaches 5 trading days, the team "
    "must re-evaluate it explicitly and decide whether to keep it or close it (a Sell or "
    "Underweight rating closes it). Each buy is a fixed US$ 1,000 with a mandatory stop-loss "
    "and price target. The Portfolio Manager reports the time "
    "horizon in trading days, between 2 and 5, never in months."
)


def pregoes_desde(dias_pregao, data_compra, data_analise, incluir_hoje):
    """
    Quantos pregoes a posicao ja tem, contando o proprio dia da compra (comprou hoje e a
    analise e depois do fechamento -> 1). Igual a Fase 3, que conta os candles diarios ate
    o ultimo fechamento: na etapa da MANHA (antes da abertura) o dia de hoje nao conta.

    dias_pregao : lista de datas 'AAAA-MM-DD' de pregao (calendario da Alpaca)
    -> int ou None (sem data de compra)
    """
    if not data_compra:
        return None
    return sum(1 for d in dias_pregao
               if data_compra <= d < data_analise or (incluir_hoje and d == data_analise))


def linha_posicao(ativo, qtd, pregoes):
    if not qtd:
        return f"Open position in {ativo}: none."
    if pregoes is None:
        dias = "an unknown number of trading days"
    else:
        dias = f"{pregoes} trading day(s)"
    texto = f"Open position in {ativo}: {qtd:g} shares, held for {dias}."
    if pregoes is not None and pregoes >= HORIZONTE:
        texto += (" The 1-week horizon has been reached: re-evaluate explicitly whether to "
                  "keep or close it.")
    return texto


def bloco(ativo, qtd, pregoes):
    """Texto que entra no contexto dos 12 agentes."""
    return f"{TEXTO_FIXO}\n{linha_posicao(ativo, qtd, pregoes)}"


def registro(texto, pregoes):
    return {"versao": VERSAO, "pregoes_posicao": pregoes, "texto": texto}


def classe_com_horizonte(TradingAgentsGraph):
    """Subclasse do grafo oficial que acrescenta o bloco do horizonte ao contexto dos
    12 agentes. Sem bloco (atributo vazio), o grafo e exatamente o que recebeu."""
    class GrafoComHorizonte(TradingAgentsGraph):
        horizonte_bloco = ""

        def resolve_instrument_context(self, ticker, asset_type="stock", trade_date=None):
            base = super().resolve_instrument_context(ticker, asset_type, trade_date)
            extra = getattr(self, "horizonte_bloco", "") or ""
            return f"{base}\n\n{extra}" if extra else base

    return GrafoComHorizonte

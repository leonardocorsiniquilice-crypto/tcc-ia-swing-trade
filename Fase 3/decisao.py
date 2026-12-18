"""
Leitura da decisao final do TradingAgents (Fase 3; igual a Fase 2).

Funcoes puras: nao usam rede, nao usam a Alpaca e nao chamam nenhum modelo.
Por isso podem ser testadas sem chave nenhuma (veja tests/test_decisao.py).

De onde vem cada informacao (conferido no codigo oficial v0.7.0,
tradingagents/agents/schemas.py):
  - Nota final em 5 niveis (Buy, Overweight, Hold, Underweight, Sell): Gestor do
    portfolio. Se o codigo nao conseguir ler a nota, devolve "REVIEW".
  - Preco de entrada e stop-loss: Trader (texto "trader_investment_plan").
  - Preco-alvo e prazo: Gestor do portfolio (texto "final_trade_decision").
  - Fase 3 (camada F3-c2): o Trader tambem propoe um preco-alvo ("**Price Target**" na
    proposta, campo acrescentado pela camada academica). Vale o alvo do Gestor; se o
    Gestor nao informar, vale o do Trader (o Gestor leu a proposta e nao a trocou).
Entrada, stop, alvo e prazo sao OPCIONAIS: o modelo pode nao informar.
"""
import re

# Aceita 215, 215.5, 1,215.50 (o codigo oficial escreve o numero puro, mas
# aceitamos virgula de milhar por seguranca).
_NUMERO = r"\$?\s*(\d[\d,]*(?:\.\d+)?)"


def _numero_positivo(texto, rotulo):
    """Acha '**<rotulo>**: <numero>' e devolve float > 0, ou None."""
    if not texto:
        return None
    achado = re.search(rf"\*\*{re.escape(rotulo)}\*\*:\s*{_NUMERO}", texto)
    if not achado:
        return None  # inclui o caso "not provided"
    try:
        valor = float(achado.group(1).replace(",", ""))
    except ValueError:
        return None
    return valor if valor > 0 else None


def _texto_do_campo(texto, rotulo):
    """Devolve o texto de '**<rotulo>**: ...' (ate o fim da linha) ou None."""
    if not texto:
        return None
    achado = re.search(rf"\*\*{re.escape(rotulo)}\*\*:[ \t]*(.+)", texto)
    if not achado:
        return None
    valor = achado.group(1).strip()
    return None if not valor or valor.lower() == "not provided" else valor


def extrair_decisao(estado_final: dict, nota: str) -> dict:
    """
    Resume a decisao de uma rodada do TradingAgents.

    estado_final : dicionario devolvido por propagate() (primeiro item)
    nota         : texto devolvido por propagate() (segundo item)

    Devolve:
      nota          'Buy' | 'Overweight' | 'Hold' | 'Underweight' | 'Sell' | 'REVIEW'
      revisar       True se a nota nao pode ser lida (nesse caso NAO operar)
      acao_trader   'Buy' | 'Hold' | 'Sell' | None
      entrada       preco de entrada sugerido pelo Trader, ou None
      stop          stop-loss sugerido pelo Trader, ou None
      alvo          preco-alvo do Gestor (ou, se ele nao deu, o do Trader), ou None
      alvo_origem   'gestor' | 'trader' | None
      prazo         prazo sugerido pelo Gestor (texto), ou None
    """
    plano_trader = (estado_final or {}).get("trader_investment_plan", "") or ""
    decisao_final = (estado_final or {}).get("final_trade_decision", "") or ""

    nota = (nota or "").strip() or "REVIEW"
    acao = re.search(r"\*\*Action\*\*:\s*(Buy|Hold|Sell)\b", plano_trader, re.IGNORECASE)
    alvo_gestor = _numero_positivo(decisao_final, "Price Target")
    alvo_trader = _numero_positivo(plano_trader, "Price Target")
    alvo = alvo_gestor if alvo_gestor is not None else alvo_trader
    origem = "gestor" if alvo_gestor is not None else ("trader" if alvo_trader is not None
                                                      else None)

    return {
        "nota": nota,
        "revisar": nota == "REVIEW",
        "acao_trader": acao.group(1).capitalize() if acao else None,
        "entrada": _numero_positivo(plano_trader, "Entry Price"),
        "stop": _numero_positivo(plano_trader, "Stop Loss"),
        "alvo": alvo,
        "alvo_origem": origem,
        "prazo": _texto_do_campo(decisao_final, "Time Horizon"),
    }

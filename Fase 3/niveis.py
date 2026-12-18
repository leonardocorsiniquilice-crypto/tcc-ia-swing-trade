"""
FASE 3 - stop-loss e preco-alvo OBRIGATORIOS (igual a Fase 2, com a camada academica).

No codigo oficial do TradingAgents o stop (Trader) e o alvo (Gestor) sao
OPCIONAIS: o modelo pode deixa-los em branco. Para as Fases 2 e 3 os dois sao
obrigatorios em toda compra. Quando a equipe decide COMPRAR (Buy/Overweight) e
falta um dos niveis, o programa faz UMA pergunta extra ao mesmo modelo da equipe,
com os relatorios dela em maos, pedindo SO o que faltou. Os niveis que a equipe ja
tinha dado nunca sao trocados. Se mesmo assim faltar, nao se compra (ordens.py).

Isto e uma chamada fora do fluxo oficial dos agentes; ela fica registrada no
log (colunas stop_source e target_source) e deve ser descrita no TCC.

Fase 3: o pedido leva tambem a camada academica (ficha + painel). A simulacao da
proposta do Trader ja esta dentro do texto da proposta (trader_investment_plan).
"""
from pydantic import BaseModel, Field, field_validator


def _numero_positivo(valor):
    """'$361.00' -> 361.0 ; 0, negativo, texto ou None -> None."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, str):
        valor = valor.replace("$", "").replace(",", "").strip()
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


class NiveisPropostos(BaseModel):
    """Resposta estruturada pedida ao modelo."""

    stop_loss: float | None = Field(
        default=None,
        description=("Stop-loss as an absolute price in USD, BELOW the current price "
                     "(e.g. 172.0). Never a percentage or a range."))
    price_target: float | None = Field(
        default=None,
        description=("Price target as an absolute price in USD, ABOVE the current price "
                     "(e.g. 215.0). Never a percentage or a range."))
    reasoning: str = Field(
        default="",
        description="One or two sentences: why these levels (support, resistance, ATR). "
                    "Write it in Brazilian Portuguese.")

    @field_validator("stop_loss", "price_target", mode="before")
    @classmethod
    def _limpar(cls, v):
        return _numero_positivo(v)


def montar_mensagens(ativo, preco_ref, relatorios, stop_atual, alvo_atual,
                    contexto_academico=""):
    """Monta o pedido (sem enviar nada). `relatorios` = dicionario do JSON de auditoria."""
    faltam = []
    if stop_atual is None:
        faltam.append("stop_loss")
    if alvo_atual is None:
        faltam.append("price_target")
    ja_definidos = []
    if stop_atual is not None:
        ja_definidos.append(f"Stop Loss = {stop_atual} (already set by the team: keep it)")
    if alvo_atual is not None:
        ja_definidos.append(f"Price Target = {alvo_atual} (already set by the team: keep it)")

    def bloco(titulo, chave):
        texto = (relatorios.get(chave) or "").strip()
        return f"{titulo}:\n{texto}\n\n" if texto else ""

    sistema = (
        "You are the Trader of a multi-agent trading team. The team has already decided "
        f"to BUY {ativo}. Your only job now is to state the missing price levels needed to "
        "place a protected buy order: a stop-loss BELOW the current price and a price "
        "target ABOVE it. State each as an absolute price in USD (for example 189.5), "
        "never a percentage or a range. Ground the levels in the team's reports: support "
        "and resistance, ATR, and the time horizon they chose. "
        "Use only the evidence provided in this prompt. Do not call external tools or "
        "search the web."
    )
    usuario = (
        f"Instrument: {ativo}. Current reference price (last daily close): {preco_ref:.2f} USD.\n\n"
        + bloco("Technical Market Report", "market_report")
        + bloco("Research Manager's investment plan", "investment_plan")
        + bloco("Trader's transaction proposal", "trader_investment_plan")
        + bloco("Portfolio Manager's final decision", "final_trade_decision")
        + (f"Academic framework and quantitative panel:\n{contexto_academico}\n\n"
           if contexto_academico else "")
        + ("Levels already defined by the team:\n- " + "\n- ".join(ja_definidos) + "\n\n"
           if ja_definidos else "")
        + f"Provide ONLY these missing fields: {', '.join(faltam)}.\n"
        f"The stop-loss must be below {preco_ref * 0.995:.2f} and the price target above "
        f"{preco_ref * 1.005:.2f}."
    )
    return [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]


def completar_niveis(ativo, preco_ref, relatorios, stop, alvo, chamar,
                     contexto_academico=""):
    """
    Completa o que faltar de stop/alvo. NUNCA troca um nivel que a equipe ja deu.

    chamar(mensagens) -> NiveisPropostos (ou None). Em producao e o chamador criado
    por criar_chamador(); nos testes e uma funcao de mentira.

    Devolve dict com: stop, alvo, stop_fonte, alvo_fonte, nota, chamou (bool).
    fonte: "fluxo_oficial" (veio da equipe), "pedido_extra" (veio da pergunta extra)
    ou "" (continua faltando).
    """
    resultado = {
        "stop": stop, "alvo": alvo,
        "stop_fonte": "fluxo_oficial" if stop is not None else "",
        "alvo_fonte": "fluxo_oficial" if alvo is not None else "",
        "nota": "", "chamou": False,
    }
    if stop is not None and alvo is not None:
        return resultado

    resultado["chamou"] = True
    try:
        proposta = chamar(montar_mensagens(ativo, preco_ref, relatorios, stop, alvo,
                                           contexto_academico))
    except Exception as erro:  # noqa: BLE001
        resultado["nota"] = f"pedido extra falhou: {type(erro).__name__}"
        return resultado
    if proposta is None:
        resultado["nota"] = "pedido extra sem resposta estruturada"
        return resultado

    novo_stop = _numero_positivo(getattr(proposta, "stop_loss", None))
    novo_alvo = _numero_positivo(getattr(proposta, "price_target", None))
    if stop is None and novo_stop is not None:
        resultado["stop"], resultado["stop_fonte"] = novo_stop, "pedido_extra"
    if alvo is None and novo_alvo is not None:
        resultado["alvo"], resultado["alvo_fonte"] = novo_alvo, "pedido_extra"
    ainda = [n for n, v in (("stop", resultado["stop"]), ("alvo", resultado["alvo"])) if v is None]
    resultado["nota"] = ("pedido extra nao trouxe: " + " e ".join(ainda)) if ainda else \
        "pedido extra completou os niveis"
    return resultado


def criar_chamador(llm, tentativas=2):
    """
    Devolve chamar(mensagens) que usa o MESMO modelo da equipe, com a mesma tecnica
    de saida estruturada do codigo oficial (tradingagents.agents.structured).
    """
    from tradingagents.agents.structured import bind_structured, invoke_structured

    estruturado = bind_structured(llm, NiveisPropostos, "Niveis (Fase 3)")

    def chamar(mensagens):
        for _ in range(max(1, tentativas)):
            resposta = invoke_structured(estruturado, mensagens, "Niveis (Fase 3)")
            if resposta is not None:
                return resposta
        return None

    return chamar

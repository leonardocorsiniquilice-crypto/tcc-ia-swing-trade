"""
FASE 3 - CONFIRMACAO DO GESTOR COM A SIMULACAO DA ORDEM EXATA (camada F3-c2, 28 out. 2026).

Por que existe: nas rodadas de 26 e 27/10/2026 a simulacao de Monte Carlo nao chegou
a quem decidiu a compra com os niveis que foram enviados:
  - o Trader nao tinha campo de preco-alvo, entao a simulacao dele nao tinha alvo;
  - o alvo era escolhido depois (pelo Gestor ou pela pergunta extra) e nunca era simulado
    antes da decisao;
  - quando o Gestor subia a nota para Buy sem o Trader ter proposto compra, ninguem via
    simulacao nenhuma.
A simulacao da operacao "como ficou" era calculada so para o registro.

O que faz: antes de QUALQUER compra nova (nota Buy/Overweight que viraria ordem), o
programa simula a ORDEM EXATA (stop e alvo definitivos, 10.000 trajetorias) e mostra ao
Gestor, com a decisao dele, o plano do Gerente de Pesquisa e a proposta do Trader. O
Gestor responde CONFIRM (a compra segue) ou CANCEL (nenhuma ordem; vale como Hold).
Quem decide continua sendo a IA: o codigo nao tem nenhum limite numerico que barre a
compra. Se a resposta nao vier (erro, limite do Gemini), a compra NAO e feita, como ja
acontece quando falta stop ou alvo (ordens.py): qualquer duvida = nenhuma ordem.

E uma chamada fora do fluxo oficial dos agentes (1 chamada por compra nova, ao mesmo
modelo), registrada no JSON de auditoria ("confirmacao_gestor") e no status do CSV.
"""
from typing import Literal

from pydantic import BaseModel, Field

from simulacao import texto_ordem

CONFIRMAR, CANCELAR = "CONFIRM", "CANCEL"


class ConfirmacaoGestor(BaseModel):
    """Resposta estruturada pedida ao Gestor."""

    decision: Literal["CONFIRM", "CANCEL"] = Field(
        description="Exactly CONFIRM (send the buy order as it is) or CANCEL (send nothing; "
                    "the position stays at zero, as a Hold).")
    reasoning: str = Field(
        default="",
        description="Three to six sentences, in Brazilian Portuguese: the simulation numbers "
                    "you weighed (probability of stop and of target, gain at the target "
                    "versus loss at the stop, VaR95), the evidence that does or does not "
                    "justify those risks, and a one-sentence pre-mortem. Tag the themes you "
                    "use, e.g. [Theme D], [Theme E].")


def ler_decisao(valor):
    """'CONFIRM'/'Confirmar'/'confirm.' -> CONFIRM ; 'CANCEL'/'Cancelar' -> CANCEL ; outro -> None."""
    texto = str(valor or "").strip().upper()
    if texto.startswith(("CONFIRM", "CONFIRMAR")):
        return CONFIRMAR
    if texto.startswith(("CANCEL", "CANCELAR")):
        return CANCELAR
    return None


def _numeros_da_ordem(preco_ref, stop, alvo, sim):
    """Resumo numerico da ordem (em ingles) para o pedido."""
    linhas = [f"- Reference price (last daily close): {preco_ref:.2f} USD; buy US$ 1,000 at "
              "the next open."]
    if stop and alvo and preco_ref:
        ganho = (alvo / preco_ref - 1) * 1000
        perda = (1 - stop / preco_ref) * 1000
        linhas.append(f"- Stop-loss {stop:.2f} ({(stop / preco_ref - 1) * 100:+.1f}%) and "
                      f"price target {alvo:.2f} ({(alvo / preco_ref - 1) * 100:+.1f}%): about "
                      f"US$ {ganho:.0f} gained at the target versus US$ {perda:.0f} lost at "
                      f"the stop, before any opening gap (reward/risk "
                      f"{(alvo - preco_ref) / (preco_ref - stop):.2f}).")
    if sim and sim.get("prob_stop") is not None and sim.get("prob_alvo") is not None:
        linhas.append(f"- Within {sim['dias']} trading days: probability of hitting the stop "
                      f"{sim['prob_stop'] * 100:.0f}%, of reaching the target "
                      f"{sim['prob_alvo'] * 100:.0f}%.")
    return "\n".join(linhas)


def montar_mensagens(ativo, preco_ref, relatorios, stop, alvo, sim, contexto_academico=""):
    """Monta o pedido de confirmacao (sem enviar nada). `relatorios` = dicionario do JSON."""

    def bloco(titulo, chave):
        texto = (relatorios.get(chave) or "").strip()
        return f"{titulo}:\n{texto}\n\n" if texto else ""

    sistema = (
        "You are the Portfolio Manager of a multi-agent trading team (Phase 3 of an academic "
        f"experiment: swing trades of 2 to 5 trading days). Your team decided to BUY {ativo}. "
        "Before the order is sent, the code simulated the EXACT order that would be placed "
        "(the definitive stop-loss and price target). Your only job now is to look at this "
        "simulation together with the team's evidence and decide: CONFIRM the buy as it is, "
        "or CANCEL it (no order; the position stays at zero, as a Hold). You cannot change "
        "the stop or the target here. Both answers are legitimate. "
        "Use only the evidence provided in this prompt. Do not call external tools or search "
        "the web."
    )
    usuario = (
        f"Instrument: {ativo}.\n\n"
        + bloco("Research Manager's investment plan", "investment_plan")
        + bloco("Trader's transaction proposal (with the simulation of the Trader's proposal)",
                "trader_investment_plan")
        + bloco("Your final decision (Portfolio Manager)", "final_trade_decision")
        + (f"Academic framework and quantitative panel:\n{contexto_academico}\n\n"
           if contexto_academico else "")
        + "THE ORDER THAT WOULD BE SENT\n"
        + _numeros_da_ordem(preco_ref, stop, alvo, sim) + "\n\n"
        + texto_ordem(sim) + "\n\n"
        "How to read the simulation (Theme D): it resamples the stock's own trading days of "
        "the last year without knowing today's signals, so it measures risk and how "
        "realistic the stop and the target are; its average result is not a forecast of "
        "this trade's edge. The edge has to come from the team's evidence (Themes A, B and "
        "C), which the framework rates as modest. VaR95 and CVaR95 include opening gaps: the "
        "stop does not cap the loss.\n\n"
        "Decide now:\n"
        "1. Compare the probability of reaching the target with the probability of hitting "
        "the stop, and the gain at the target with the loss at the stop.\n"
        "2. Ask whether the team's evidence gives an edge large enough to justify these "
        "risks over the next 5 trading days.\n"
        "3. If the Trader's action differed from the Research Manager's recommendation, say "
        "which evidence justifies following the Trader.\n"
        "4. Pre-mortem: if this trade fails, what is the most likely reason?\n"
        "Answer with decision = CONFIRM or CANCEL, and the reasoning in Brazilian Portuguese."
    )
    return [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]


def confirmar(ativo, preco_ref, relatorios, stop, alvo, sim, chamar, contexto_academico=""):
    """
    Pede a confirmacao ao Gestor. chamar(mensagens) -> ConfirmacaoGestor (ou None).

    Devolve dict: decisao (CONFIRM | CANCEL | None), motivo, nota, chamou (bool).
    decisao None = nao houve resposta valida (a compra nao e feita).
    """
    resultado = {"decisao": None, "motivo": "", "nota": "", "chamou": True}
    try:
        resposta = chamar(montar_mensagens(ativo, preco_ref, relatorios or {}, stop, alvo, sim,
                                           contexto_academico))
    except Exception as erro:  # noqa: BLE001
        resultado["nota"] = f"confirmacao falhou: {type(erro).__name__}"
        return resultado
    if resposta is None:
        resultado["nota"] = "confirmacao sem resposta estruturada"
        return resultado
    decisao = ler_decisao(getattr(resposta, "decision", None))
    resultado["motivo"] = " ".join(str(getattr(resposta, "reasoning", "") or "").split())
    if decisao is None:
        resultado["nota"] = (f"resposta ilegivel: {str(getattr(resposta, 'decision', ''))[:40]!r}")
        return resultado
    resultado["decisao"] = decisao
    resultado["nota"] = ("o Gestor CONFIRMOU a compra depois de ver a simulacao da ordem"
                         if decisao == CONFIRMAR else
                         "o Gestor CANCELOU a compra depois de ver a simulacao da ordem")
    return resultado


def criar_chamador(llm, tentativas=2):
    """
    Devolve chamar(mensagens) que usa o MESMO modelo da equipe, com a mesma tecnica de
    saida estruturada do codigo oficial (tradingagents.agents.structured).
    """
    from tradingagents.agents.structured import bind_structured, invoke_structured

    estruturado = bind_structured(llm, ConfirmacaoGestor, "Confirmacao do Gestor (Fase 3)")

    def chamar(mensagens):
        for _ in range(max(1, tentativas)):
            resposta = invoke_structured(estruturado, mensagens,
                                         "Confirmacao do Gestor (Fase 3)")
            if resposta is not None and ler_decisao(getattr(resposta, "decision", None)):
                return resposta
        return None

    return chamar

"""
FASE 3 - checagem rapida ANTES DA ABERTURA (etapa da manha).

A equipe completa analisa a noite (depois do fechamento). De manha, antes da
abertura, o programa faz UMA pergunta ao mesmo modelo, com:
  - a decisao da noite (nota, resumo, stop e alvo);
  - as noticias publicadas desde a analise da noite, buscadas pelas MESMAS rotas
    oficiais do TradingAgents (noticias da empresa e noticias globais). Desde 03/11/2026
    as noticias da empresa vem de duas fontes, Yahoo Finance + Benzinga pela Alpaca
    (noticias_alpaca.py); as globais continuam so no Yahoo;
  - o ultimo preco negociado (feed IEX da Alpaca) comparado ao da noite.
A pergunta e so: houve fato novo relevante que poderia mudar a decisao?
  - nao -> vale a decisao da noite;
  - sim, ou se a checagem falhar -> a equipe completa analisa de novo (executar_fase3.py).
Alem disso, uma variacao de preco grande (GATILHO_VARIACAO, padrao 4%) desde a noite
manda reanalisar mesmo que o modelo diga que nao ha fato relevante.

Esta pergunta e uma etapa FORA do fluxo oficial dos agentes (como a de niveis.py):
fica registrada no log (colunas stage, morning_check, check_reason) e deve ser
descrita no TCC.

Fase 3: a pergunta leva tambem a camada academica (a ficha e o painel da noite), para
que tambem esta decisao seja tomada depois de consultar o material academico
("antes de qualquer decisao"). O texto do pedido continua o da Fase 2.
"""
from pydantic import BaseModel, Field

LIMITE_TEXTO = 6000      # caracteres das noticias globais (protege a cota de tokens)
LIMITE_EMPRESA = 18000   # caracteres das noticias da empresa (desde 03/11/2026: duas fontes)


class ChecagemManha(BaseModel):
    """Resposta estruturada pedida ao modelo."""

    fato_relevante: bool = Field(
        description=("True if, since last night's analysis, there is NEW material information "
                     "that could plausibly change the team's rating for this stock (earnings or "
                     "guidance surprise, M&A, regulatory or legal action, management change, "
                     "major product event, war, sanctions, major political unrest, macro shock, "
                     "or a large pre-market price move). False if nothing new and material."))
    motivo: str = Field(
        default="",
        description="One to three sentences, in Brazilian Portuguese, explaining the answer.")


def buscar_noticias(ativo, desde, ate, rota=None):
    """
    Noticias da empresa (desde..ate) e globais, pelas fontes oficiais do TradingAgents.
    `rota` e o route_to_vendor oficial (injetavel para testes). Nunca levanta excecao.
    """
    if rota is None:
        from tradingagents.dataflows.router import route_to_vendor as rota
    partes = []
    for titulo, metodo, args, limite in (
        (f"Company news for {ativo} ({desde} to {ate})", "get_news", (ativo, desde, ate),
         LIMITE_EMPRESA),
        (f"Global/macro news (as of {ate})", "get_global_news", (ate, 2, 15), LIMITE_TEXTO),
    ):
        try:
            texto = str(rota(metodo, *args) or "").strip() or "(no articles returned)"
        except Exception as erro:  # noqa: BLE001
            texto = f"(source unavailable: {type(erro).__name__})"
        partes.append(f"{titulo}:\n{texto[:limite]}")
    return "\n\n".join(partes)


def variacao_percentual(preco_noite, preco_agora):
    """(agora - noite) / noite em %, ou None se faltar algum preco."""
    if not preco_noite or not preco_agora or preco_noite <= 0:
        return None
    return (preco_agora - preco_noite) / preco_noite * 100


def montar_mensagens(ativo, pacote_noite, noticias, preco_noite, preco_agora, momento_agora,
                    contexto_academico=""):
    resumo = pacote_noite.get("resumo") or {}
    relatorios = pacote_noite.get("relatorios") or {}
    niveis = pacote_noite.get("niveis") or {}
    stop = resumo.get("stop") or niveis.get("stop")
    alvo = resumo.get("alvo") or niveis.get("alvo")
    var = variacao_percentual(preco_noite, preco_agora)
    if var is None:
        linha_preco = "Latest traded price: unavailable."
    else:
        linha_preco = (f"Reference price last night: {preco_noite:.2f} USD. Latest traded price "
                       f"(IEX, {momento_agora}): {preco_agora:.2f} USD ({var:+.2f}%).")
    sistema = (
        "You are the Portfolio Manager of a multi-agent trading team. Last night, after the "
        f"market close, the team analysed {ativo} and reached the decision below. It is now "
        "before today's market open. Your only job is to decide whether NEW information that "
        "appeared since last night's analysis is material enough that the whole team must "
        "meet again before any order is placed. Do not re-do the analysis and do not change "
        "the decision yourself. Old news already reflected in last night's reports is NOT new. "
        "If you are unsure whether something is material, answer that it is. "
        "Use only the evidence provided in this prompt. Do not call external tools or search "
        "the web."
    )
    usuario = (
        f"Instrument: {ativo}.\n"
        f"Last night's analysis date: {pacote_noite.get('data_analise')}.\n"
        f"Last night's rating: {resumo.get('nota')}. Trader action: {resumo.get('acao_trader')}. "
        f"Stop loss: {stop}. Price target: {alvo}. Time horizon: {resumo.get('prazo')}.\n\n"
        "Last night's Portfolio Manager decision:\n"
        f"{(relatorios.get('final_trade_decision') or '').strip()[:4000]}\n\n"
        f"{linha_preco}\n\n"
        + (f"Academic framework and last night's quantitative panel (reference for this "
           f"check):\n{contexto_academico}\n\n" if contexto_academico else "")
        + f"News since last night:\n{noticias}\n\n"
        "Answer: is there new material information (fato_relevante) and why (motivo, in "
        "Brazilian Portuguese)?"
    )
    return [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]


def checar(ativo, pacote_noite, noticias, preco_noite, preco_agora, momento_agora, chamar,
           gatilho_variacao=4.0, contexto_academico=""):
    """
    Faz a checagem. Devolve dict:
      relevante : True (reanalisar) | False (vale a noite) | None (checagem falhou -> reanalisar)
      motivo    : texto curto
      variacao  : % desde a noite (ou None)
      gatilho   : True se a variacao de preco sozinha mandou reanalisar
    Nunca levanta excecao.
    """
    var = variacao_percentual(preco_noite, preco_agora)
    resultado = {"relevante": None, "motivo": "", "variacao": round(var, 2) if var is not None
                 else None, "gatilho": False, "chamou": True}
    try:
        resposta = chamar(montar_mensagens(ativo, pacote_noite, noticias, preco_noite,
                                           preco_agora, momento_agora, contexto_academico))
    except Exception as erro:  # noqa: BLE001
        resposta = None
        resultado["motivo"] = f"checagem falhou: {type(erro).__name__}"
    if resposta is not None and isinstance(getattr(resposta, "fato_relevante", None), bool):
        resultado["relevante"] = resposta.fato_relevante
        resultado["motivo"] = " ".join(str(getattr(resposta, "motivo", "") or "").split())[:600]
    elif not resultado["motivo"]:
        resultado["motivo"] = "checagem sem resposta estruturada"

    if var is not None and gatilho_variacao and abs(var) >= gatilho_variacao:
        resultado["gatilho"] = True
        if resultado["relevante"] is not True:
            resultado["relevante"] = True
            resultado["motivo"] = (f"variacao de {var:+.2f}% desde a noite (gatilho "
                                   f"{gatilho_variacao:g}%). " + resultado["motivo"]).strip()
    return resultado


def criar_chamador_checagem(llm, tentativas=2):
    """Mesmo modelo da equipe, com a saida estruturada do codigo oficial."""
    from tradingagents.agents.structured import bind_structured, invoke_structured

    estruturado = bind_structured(llm, ChecagemManha, "Checagem da manha (Fase 3)")

    def chamar(mensagens):
        for _ in range(max(1, tentativas)):
            resposta = invoke_structured(estruturado, mensagens, "Checagem da manha (Fase 3)")
            if resposta is not None:
                return resposta
        return None

    return chamar

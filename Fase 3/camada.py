"""
FASE 3 - CAMADA ACADEMICA: o que a Fase 3 acrescenta a equipe oficial da Fase 2.

  1. FICHA ACADEMICA (texto fixo, materiais/ficha_academica.md): 5 temas teoricos com
     referencias e uma linha por papel. Versao e hash ficam gravados em cada decisao.
  2. PAINEL QUANTITATIVO (painel.py): numeros calculados pelo codigo para a acao do dia.
  3. SIMULACAO DA PROPOSTA DO TRADER (simulacao.py): logo depois do Trader, antes do
     debate de risco.

Como chega aos agentes, SEM editar os arquivos oficiais do TradingAgents v0.7.0:
  - Ficha + painel: o texto de contexto da acao ("instrument_context"), que o codigo
    oficial monta em TradingAgentsGraph.resolve_instrument_context e entrega aos 12
    agentes (4 analistas, Bull, Bear, Gerente de Pesquisa, Trader, 3 de risco e Gestor).
    A subclasse GrafoAcademico acrescenta a camada a esse texto.
  - Simulacao: GrafoAcademico envolve o no do Trader (a funcao create_trader usada pela
    montagem oficial do grafo). Depois que o Trader responde, a simulacao da proposta dele
    (stop E alvo) e acrescentada ao texto "trader_investment_plan", que a equipe de risco
    e o Gestor leem.

Desde a camada F3-c2 (28 out. 2026, junto com a ficha F3-v3):
  - Alvo do Trader: o formulario oficial do Trader (TraderProposal) nao tem campo de
    preco-alvo, so stop. Sem alvo a simulacao nao mostrava a chance de chegar ao alvo.
    Durante a montagem do grafo, o formulario do Trader ganha o campo opcional
    "price_target" (subclasse do oficial) e o texto da proposta ganha a linha
    "**Price Target**". Nada mais muda no Trader (mesmo prompt oficial).
  - Analista de sentimento: e o unico analista com formulario fixo (SentimentReport), e o
    pedido de marcar os temas ficava no meio do prompt, antes de instrucoes longas; no
    ensaio e nas rodadas de 26 e 27/10 ele nao marcou tema nenhum. Agora uma instrucao
    curta (INSTRUCAO_SENTIMENTO) vai no FIM da mensagem dele.
As trocas valem so durante a montagem do grafo (formulario) ou durante a chamada do
proprio agente (texto) e sao desfeitas logo depois: os arquivos oficiais nao mudam.
"""
import contextlib
import hashlib
import re
from pathlib import Path

ARQUIVO_FICHA = Path("materiais") / "ficha_academica.md"
# Versao das instrucoes que a camada acrescenta por codigo (alvo do Trader, fim do prompt
# do analista de sentimento, confirmacao do Gestor). Fica gravada em cada analise.
CAMADA_VERSAO = "F3-c2"

INSTRUCAO_SENTIMENTO = (
    "ACADEMIC LAYER (Phase 3), REQUIRED LAST SECTION OF THE NARRATIVE: after item (5), add "
    "a section titled \"(6) Academic themes\" with 3 to 6 sentences that apply the academic "
    "framework given above to these data. Theme B: is the recent price move shown in the "
    "quantitative panel explained by concrete public news in these sources, or does it look "
    "like crowd excitement or fear without news? Theme E: are there signs of euphoria, "
    "panic, loss aversion or the disposition effect in the posts? Quote the panel numbers "
    "exactly as given and tag each point with [Theme B] or [Theme E] (keep the tags in "
    "English). If a source was unavailable, say that it cannot support the theme."
)
_VERSAO = re.compile(r"\(Phase 3 of the experiment, version ([^)]+)\)")
# Referencia explicita a um ou mais temas, marcada ou no meio do texto:
#   [Theme A]  [Tema B]  [Theme A, Theme C]  (Temas A e B)  (Themes A & B)  Tema D/E
# A palavra Theme/Tema aceita maiuscula ou minuscula; a LETRA tem de ser maiuscula (o "e"
# de "Temas A e B" e conjuncao) e nao pode continuar numa palavra ("E-commerce", "Analyst").
_PALAVRA_TEMA = r"(?i:\b(?:themes?|temas?))"
_LETRA = r"[A-E](?![\w-])"
_JUNCAO = r"\s*(?:,|&|/|\+|;|\be\b|\band\b|\by\b)\s*"
_REF_TEMA = re.compile(rf"{_PALAVRA_TEMA}\s+({_LETRA}(?:{_JUNCAO}(?:{_PALAVRA_TEMA}\s+)?{_LETRA})*)")
_LETRAS = re.compile(r"[A-E](?![\w-])")
MARCA_SIMULACAO = "ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL"
_ACAO = re.compile(r"\*\*Action\*\*:\s*(Buy|Hold|Sell)\b", re.IGNORECASE)
_STOP = re.compile(r"\*\*Stop Loss\*\*:\s*\$?\s*(\d[\d,]*(?:\.\d+)?)")
_ALVO = re.compile(r"\*\*Price Target\*\*:\s*\$?\s*(\d[\d,]*(?:\.\d+)?)")


# ------------------------------------------------------------------ ficha
def carregar_ficha(pasta):
    """-> {"texto", "versao", "sha"}. Levanta FileNotFoundError se a ficha nao existir."""
    caminho = Path(pasta) / ARQUIVO_FICHA
    texto = caminho.read_text(encoding="utf-8").strip()
    if not texto:
        raise ValueError(f"a ficha esta vazia: {caminho}")
    achado = _VERSAO.search(texto)
    return {"texto": texto, "versao": achado.group(1).strip() if achado else "sem_versao",
            "sha": hashlib.sha256(texto.encode("utf-8")).hexdigest()[:12],
            "palavras": len(texto.split())}


def montar_bloco(ficha_texto, painel_texto):
    """O texto que vai para o contexto dos 12 agentes: ficha + painel da acao."""
    return (f"{ficha_texto}\n\n{painel_texto}").strip()


def sem_texto_do_codigo(texto):
    """Tira do texto o que o CODIGO escreveu (a simulacao acrescentada a proposta do
    Trader, que menciona o Tema D): so conta o que os agentes escreveram."""
    texto = str(texto or "")
    i = texto.find(MARCA_SIMULACAO)
    return texto[:i] if i >= 0 else texto


def contar_temas(*textos):
    """
    Quantas vezes cada tema foi citado explicitamente: cada letra de cada referencia conta
    1 ("[Theme A]" -> A; "[Tema A, Tema C]" -> A e C; "conforme o Tema B" -> B).
    """
    contagem = {t: 0 for t in "ABCDE"}
    for texto in textos:
        for grupo in _REF_TEMA.findall(sem_texto_do_codigo(texto)):
            for letra in _LETRAS.findall(grupo):
                contagem[letra] += 1
    return contagem


def contagem_em_texto(contagem):
    return ";".join(f"{t}={contagem[t]}" for t in "ABCDE")


# Os 12 agentes e onde cada um escreve no estado final do TradingAgents v0.7.0.
# Nos debates, cada lado tem o proprio historico (o "history" junta os dois e a ultima
# fala repete o mesmo texto: usar mais de um contaria a mesma citacao duas vezes).
TEXTOS_POR_AGENTE = (
    ("market_analyst", ("market_report",)),
    ("sentiment_analyst", ("sentiment_report",)),
    ("news_analyst", ("news_report",)),
    ("fundamentals_analyst", ("fundamentals_report",)),
    ("bull_researcher", ("investment_debate_state", "bull_history")),
    ("bear_researcher", ("investment_debate_state", "bear_history")),
    ("research_manager", ("investment_plan",)),
    ("trader", ("trader_investment_plan",)),
    ("aggressive_risk", ("risk_debate_state", "aggressive_history")),
    ("conservative_risk", ("risk_debate_state", "conservative_history")),
    ("neutral_risk", ("risk_debate_state", "neutral_history")),
    ("portfolio_manager", ("final_trade_decision",)),
)


def _pegar(relatorios, caminho):
    valor = relatorios
    for chave in caminho:
        valor = valor.get(chave) if isinstance(valor, dict) else None
    return valor if isinstance(valor, str) else ""


_DEBATES = (
    ("investment_debate", {"bull_researcher": "bull_history",
                           "bear_researcher": "bear_history"}),
    ("risk_debate", {"aggressive_risk": "aggressive_history",
                     "conservative_risk": "conservative_history",
                     "neutral_risk": "neutral_history"}),
)


def temas_por_agente(relatorios):
    """
    {agente: {"A": n, ..., "E": n}} para os 12 agentes, cada texto contado UMA vez.
    No TradingAgents v0.7.0 o "history" de um debate e a soma das falas de cada lado. Se
    os historicos de cada lado nao baterem com o "history" (faltando ou incompletos), o
    debate conta pelo "history" numa chave propria ("investment_debate"/"risk_debate") e
    os agentes daquele debate ficam None (sem atribuicao), para nada contar duas vezes.
    """
    relatorios = relatorios or {}
    contagens = {nome: contar_temas(_pegar(relatorios, caminho))
                 for nome, caminho in TEXTOS_POR_AGENTE}
    for debate, lados in _DEBATES:
        historico = contar_temas(_pegar(relatorios, (f"{debate}_state", "history")))
        soma_lados = somar_temas({nome: contagens[nome] for nome in lados})
        if any(historico.values()) and historico != soma_lados:
            contagens[debate] = historico
            for nome in lados:
                contagens[nome] = None
    return contagens


def somar_temas(por_agente):
    total = {t: 0 for t in "ABCDE"}
    for contagem in (por_agente or {}).values():
        for t in total:
            total[t] += int((contagem or {}).get(t, 0))
    return total


# ------------------------------------------------------------------ trader
def ler_proposta(plano):
    """Acao e stop da proposta do Trader (formato oficial **Action** / **Stop Loss**)."""
    acao = _ACAO.search(plano or "")
    stop = _STOP.search(plano or "")
    valor = None
    if stop:
        try:
            valor = float(stop.group(1).replace(",", ""))
        except ValueError:
            valor = None
    return (acao.group(1).capitalize() if acao else None), (valor if valor and valor > 0
                                                             else None)


def ler_alvo(plano):
    """Preco-alvo da proposta do Trader ('**Price Target**: 432.0'), ou None."""
    achado = _ALVO.search(sem_texto_do_codigo(plano or ""))
    if not achado:
        return None
    try:
        valor = float(achado.group(1).replace(",", ""))
    except ValueError:
        return None
    return valor if valor > 0 else None


def criar_simulador(precos, ativo, data, simular, texto_proposta, semente):
    """
    Funcao chamada logo depois do Trader: le a proposta (acao, stop e alvo), simula se for
    compra e devolve (texto_para_os_agentes, dados_para_o_registro).
    """
    def simulador(plano):
        acao, stop = ler_proposta(plano)
        if acao != "Buy":
            return texto_proposta(None, acao), {"acao_trader": acao, "simulou": False}
        alvo = ler_alvo(plano)
        res = simular(precos, stop=stop, alvo=alvo, semente=semente)
        return texto_proposta(res, acao), {"acao_trader": acao, "simulou": True, **res}
    return simulador


# ------------------------------------------------------- trocas temporarias
@contextlib.contextmanager
def trocado(modulo, nome, novo):
    """Troca modulo.nome por `novo` so dentro do bloco `with` (e desfaz sempre)."""
    antigo = getattr(modulo, nome)
    setattr(modulo, nome, novo)
    try:
        yield antigo
    finally:
        setattr(modulo, nome, antigo)


def proposta_com_alvo(TraderProposal):
    """
    Subclasse do formulario oficial do Trader com o campo opcional price_target (o resto
    igual: mesmos campos, mesma validacao).
    """
    from pydantic import Field, field_validator
    from tradingagents.agents.schemas import _coerce_optional_float

    class TraderProposalComAlvo(TraderProposal):
        price_target: float | None = Field(
            default=None,
            description=(
                "Take-profit price target as an absolute price in the instrument's quote "
                "currency (e.g. 215.0), never a percentage or a range. For a Buy, give it "
                "together with the stop-loss: every buy in this experiment needs both, and "
                "the code simulates the whole order."),
        )

        @field_validator("price_target", mode="before")
        @classmethod
        def _alvo_nulo(cls, v):
            return _coerce_optional_float(v)

    return TraderProposalComAlvo


def render_com_alvo(render_oficial):
    """O texto oficial da proposta + a linha '**Price Target**' antes da linha final."""
    def render(proposta):
        texto = render_oficial(proposta)
        alvo = getattr(proposta, "price_target", None)
        linha = f"**Price Target**: {alvo if alvo is not None else 'not provided'}"
        marca = "\n\nFINAL TRANSACTION PROPOSAL:"
        i = texto.rfind(marca)
        return f"{texto[:i]}\n\n{linha}{texto[i:]}" if i >= 0 else f"{texto}\n\n{linha}"
    return render


def envolver_sentimento(no_original, grafo):
    """
    O no do analista de sentimento com INSTRUCAO_SENTIMENTO no FIM da mensagem dele (so
    quando a camada academica esta preparada). A funcao oficial que monta a mensagem e
    trocada so durante a chamada deste no.
    """
    import tradingagents.agents.analysts.sentiment_analyst as modulo_sent

    def no(state):
        if not (grafo.camada or {}).get("bloco"):
            return no_original(state)
        original = modulo_sent._build_system_message

        def montar(*args, **kwargs):
            return f"{original(*args, **kwargs)}\n\n{INSTRUCAO_SENTIMENTO}"
        with trocado(modulo_sent, "_build_system_message", montar):
            return no_original(state)
    return no


def envolver_trader(no_original, grafo):
    """
    O no do Trader (com o alvo no texto da proposta), seguido da simulacao da proposta
    (se a camada estiver preparada).
    """
    from langchain_core.messages import AIMessage
    import tradingagents.agents.trader.trader as modulo_trader

    def no(state):
        if (grafo.camada or {}).get("bloco"):
            with trocado(modulo_trader, "render_trader_proposal",
                         render_com_alvo(modulo_trader.render_trader_proposal)):
                resultado = no_original(state)
        else:
            resultado = no_original(state)
        simulador = (grafo.camada or {}).get("simulador")
        if simulador is None:
            return resultado
        plano = resultado.get("trader_investment_plan") or ""
        try:
            texto, dados = simulador(plano)
        except Exception as erro:  # noqa: BLE001 (a simulacao nunca derruba a analise)
            texto = ("ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL\n- Unavailable today "
                     "(calculation failed); do not guess its values.")
            dados = {"erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
        grafo.camada["simulacao"] = dados
        grafo.camada["simulacao_texto"] = texto
        novo = f"{plano}\n\n{texto}"
        resultado = dict(resultado)
        resultado["trader_investment_plan"] = novo
        resultado["messages"] = [AIMessage(content=novo)]
        return resultado
    return no


def classe_grafo_academico(TradingAgentsGraph):
    """
    Cria a subclasse do grafo oficial. (Funcao, e nao classe solta, para que os testes
    possam montar o grafo oficial com um modelo de mentira.)
    """
    class GrafoAcademico(TradingAgentsGraph):
        def __init__(self, *args, **kwargs):
            import tradingagents.agents.trader.trader as modulo_trader
            import tradingagents.graph.setup as montagem

            self.camada = {"bloco": "", "simulador": None, "simulacao": None,
                           "simulacao_texto": ""}
            trader_oficial = montagem.create_trader
            sentimento_oficial = montagem.create_sentiment_analyst
            with contextlib.ExitStack() as trocas:
                # formulario do Trader com o campo de alvo (usado ao criar o no do Trader)
                trocas.enter_context(trocado(
                    modulo_trader, "TraderProposal",
                    proposta_com_alvo(modulo_trader.TraderProposal)))
                trocas.enter_context(trocado(
                    montagem, "create_trader",
                    lambda llm: envolver_trader(trader_oficial(llm), self)))
                trocas.enter_context(trocado(
                    montagem, "create_sentiment_analyst",
                    lambda llm: envolver_sentimento(sentimento_oficial(llm), self)))
                super().__init__(*args, **kwargs)

        def preparar_camada(self, bloco, simulador):
            """Chamado antes de cada propagate(): a camada da acao da vez."""
            self.camada = {"bloco": bloco or "", "simulador": simulador, "simulacao": None,
                           "simulacao_texto": ""}

        def resolve_instrument_context(self, ticker, asset_type="stock", trade_date=None):
            base = super().resolve_instrument_context(ticker, asset_type, trade_date)
            bloco = (self.camada or {}).get("bloco") or ""
            return f"{base}\n\n{bloco}" if bloco else base

    return GrafoAcademico

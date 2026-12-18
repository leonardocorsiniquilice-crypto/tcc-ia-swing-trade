"""
Teste com o GRAFO OFICIAL do TradingAgents v0.7.0 (os 12 agentes de verdade, com os
prompts oficiais) e um modelo de linguagem DE MENTIRA que so registra o que recebe.

Confere o essencial da Fase 3:
  - a ficha academica e o painel chegam ao prompt de CADA UM dos 12 agentes;
  - a simulacao da proposta do Trader chega aos 3 analistas de risco e ao Gestor
    (e NAO aos agentes que falam antes do Trader);
  - a simulacao nao atrapalha a leitura oficial da proposta (acao e stop);
  - nenhum arquivo oficial do TradingAgents e alterado (as trocas do create_trader, do
    create_sentiment_analyst e do formulario do Trader sao desfeitas assim que o grafo
    fica pronto; as trocas de texto valem so durante a chamada do proprio agente);
  - (camada F3-c2) o Trader propoe o alvo, a simulacao usa stop E alvo, e a instrucao
    dos temas vai no FIM do prompt do analista de sentimento (e so no dele).
Nao usa rede nem chave.
"""
import importlib.util
from pathlib import Path

import pytest

ta = pytest.importorskip("tradingagents")
pytest.importorskip("langgraph")

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

PASTA = Path(__file__).resolve().parent.parent
MARCA_FICHA = "ACADEMIC FRAMEWORK FOR THIS TEAM"
MARCA_PAINEL = "QUANTITATIVE PANEL FOR NVDA"
MARCA_SIM = "ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL"

# frase de cada prompt oficial que identifica o agente
AGENTES = {
    "tecnico": "select the **most relevant indicators**",
    "fundamentos": "analyzing fundamental information over the past week",
    "noticias": "You are a news researcher",
    "sentimento": "financial market sentiment analyst",
    "bull": "You are a Bull Analyst",
    "bear": "You are a Bear Analyst",
    "gerente": "As the Research Manager and debate facilitator",
    "trader": "You are a trading agent analyzing market data",
    "agressivo": "As the Aggressive Risk Analyst",
    "conservador": "As the Conservative Risk Analyst",
    "neutro": "As the Neutral Risk Analyst",
    "gestor": "As the Portfolio Manager, synthesize",
}
DEPOIS_DO_TRADER = {"agressivo", "conservador", "neutro", "gestor"}


def _importar(nome):
    spec = importlib.util.spec_from_file_location(f"{nome}_f3teste", PASTA / f"{nome}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _texto(entrada):
    if isinstance(entrada, str):
        return entrada
    if hasattr(entrada, "to_messages"):
        entrada = entrada.to_messages()
    partes = []
    for m in entrada if isinstance(entrada, list) else [entrada]:
        partes.append(str(m.get("content") if isinstance(m, dict) else getattr(m, "content", m)))
    return "\n".join(partes)


class ModeloFalso(BaseChatModel):
    prompts: list = []

    @property
    def _llm_type(self):
        return "falso"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(_texto(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(
            content="Relatorio de teste. [Theme A] [Theme D]"))])

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        from tradingagents.agents import schemas as s

        def responder(entrada):
            self.prompts.append(_texto(entrada))
            if isinstance(schema, type) and issubclass(schema, s.TraderProposal):
                campos = dict(action="Buy", reasoning="teste [Theme D]", entry_price=100.0,
                              stop_loss=96.0)
                if "price_target" in schema.model_fields:     # formulario da camada F3-c2
                    campos["price_target"] = 104.0
                return schema(**campos)
            if schema is s.PortfolioDecision:
                return s.PortfolioDecision(rating="Buy", executive_summary="ok",
                                           investment_thesis="tese [Theme E]",
                                           price_target=108.0, time_horizon="1 week")
            if schema is s.ResearchPlan:
                return s.ResearchPlan(recommendation="Buy", rationale="r [Theme B]",
                                      strategic_actions="a")
            if schema is s.SentimentReport:
                return s.SentimentReport(overall_band="Neutral", overall_score=5,
                                         confidence="low", narrative="n")
            if getattr(schema, "__name__", "") == "ConfirmacaoGestor":
                return schema(decision="CONFIRM", reasoning="confirmo [Theme D]")
            raise AssertionError(f"schema inesperado: {schema}")
        return RunnableLambda(responder)


@pytest.fixture
def grafo(tmp_path, monkeypatch):
    import tradingagents.agents.analysts.sentiment_analyst as sent
    import tradingagents.graph.setup as montagem
    import tradingagents.graph.trading_graph as tg
    from tradingagents.default_config import build_default_config

    modelo = ModeloFalso()
    ModeloFalso.prompts = []

    class Cliente:
        def __init__(self, *a, **k):
            pass

        def get_llm(self):
            return modelo

    monkeypatch.setattr(tg, "create_tier_client", lambda *a, **k: Cliente())
    monkeypatch.setattr(tg, "resolve_instrument_identity", lambda t: {})
    monkeypatch.setattr(sent, "jev_screen", lambda t: None)
    monkeypatch.setattr(sent, "fetch_stocktwits_messages", lambda *a, **k: "(none)")
    monkeypatch.setattr(sent, "fetch_reddit_posts", lambda *a, **k: "(none)")
    monkeypatch.setattr(sent.get_news, "func", lambda *a, **k: "(none)")

    import tradingagents.agents.trader.trader as modulo_trader

    camada = _importar("camada")
    simulacao = _importar("simulacao")
    original = montagem.create_trader
    sentimento_original = montagem.create_sentiment_analyst
    formulario_original = modulo_trader.TraderProposal
    Grafo = camada.classe_grafo_academico(tg.TradingAgentsGraph)
    config = build_default_config()
    config.update({"llm_provider": "google", "deep_think_llm": "x", "quick_think_llm": "x",
                   "max_debate_rounds": 1, "max_risk_discuss_rounds": 1,
                   "results_dir": str(tmp_path / "r"), "data_cache_dir": str(tmp_path / "c"),
                   "memory_log_path": str(tmp_path / "m" / "mem.md")})
    g = Grafo(debug=False, config=config)
    assert montagem.create_trader is original          # as trocas foram desfeitas
    assert montagem.create_sentiment_analyst is sentimento_original
    assert modulo_trader.TraderProposal is formulario_original
    return g, modelo, camada, simulacao


def _precos(n=300):
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(1)
    fech = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    return pd.DataFrame({"Date": pd.bdate_range("2025-01-01", periods=n), "Open": fech,
                         "High": fech * 1.01, "Low": fech * 0.99, "Close": fech})


def _quem(prompt):
    achados = [nome for nome, frase in AGENTES.items() if frase in prompt]
    return achados[0] if len(achados) == 1 else None


def test_camada_chega_aos_12_agentes_e_simulacao_so_depois_do_trader(grafo):
    g, modelo, camada, simulacao = grafo
    ficha = camada.carregar_ficha(PASTA)
    bloco = camada.montar_bloco(ficha["texto"], f"{MARCA_PAINEL} (teste)")
    sim = camada.criar_simulador(_precos(), "NVDA", "2026-10-23", simulacao.simular,
                                 simulacao.texto_proposta, semente=7)
    g.preparar_camada(bloco, sim)

    estado, nota = g.propagate("NVDA", "2026-10-23")

    vistos = {}
    for prompt in modelo.prompts:
        nome = _quem(prompt)
        if nome:
            vistos.setdefault(nome, []).append(prompt)
    assert set(vistos) == set(AGENTES), f"faltou: {set(AGENTES) - set(vistos)}"
    for nome, prompts in vistos.items():
        for p in prompts:
            assert MARCA_FICHA in p and MARCA_PAINEL in p, nome
            assert ("ROLE EMPHASIS" in p) and ("[Theme A]" in p), nome
            tem_sim = MARCA_SIM in p
            assert tem_sim == (nome in DEPOIS_DO_TRADER), nome

    # a proposta continua legivel pelo programa (acao e stop oficiais) e agora tem o alvo
    plano = estado["trader_investment_plan"]
    assert MARCA_SIM in plano and "**Action**: Buy" in plano and "**Stop Loss**: 96.0" in plano
    assert "**Price Target**: 104.0" in plano
    assert plano.index("**Price Target**") < plano.index("FINAL TRANSACTION PROPOSAL")
    assert camada.ler_proposta(plano) == ("Buy", 96.0) and camada.ler_alvo(plano) == 104.0
    assert g.camada["simulacao"]["simulou"] and g.camada["simulacao"]["stop"] == 96.0
    assert g.camada["simulacao"]["alvo"] == 104.0 and "Proposed target 104.00" in plano

    # instrucao dos temas so no analista de sentimento, no FIM da mensagem dele
    for nome, prompts in vistos.items():
        for p in prompts:
            assert (camada.INSTRUCAO_SENTIMENTO in p) == (nome == "sentimento"), nome
    p_sent = vistos["sentimento"][0]
    assert p_sent.index(camada.INSTRUCAO_SENTIMENTO) > p_sent.index("## Output fields")
    # as trocas de texto foram desfeitas depois das chamadas
    import tradingagents.agents.analysts.sentiment_analyst as sent
    import tradingagents.agents.trader.trader as modulo_trader
    assert sent._build_system_message.__module__ == sent.__name__
    assert modulo_trader.render_trader_proposal.__module__ == "tradingagents.agents.schemas"
    assert nota == "Buy"
    contagem = camada.contar_temas(estado["market_report"], estado["final_trade_decision"])
    assert contagem["A"] >= 1 and contagem["E"] >= 1


def test_sem_camada_preparada_o_grafo_funciona_como_o_oficial(grafo):
    g, modelo, camada, simulacao = grafo
    estado, nota = g.propagate("NVDA", "2026-10-23")
    assert MARCA_SIM not in estado["trader_investment_plan"]
    assert "**Price Target**" not in estado["trader_investment_plan"]
    assert not any(MARCA_FICHA in p for p in modelo.prompts)
    assert not any(camada.INSTRUCAO_SENTIMENTO in p for p in modelo.prompts)


def test_simulacao_que_falha_nao_derruba_a_analise(grafo):
    g, modelo, camada, simulacao = grafo

    def quebra(plano):
        raise RuntimeError("falhou")
    g.preparar_camada("bloco", quebra)
    estado, nota = g.propagate("NVDA", "2026-10-23")
    assert "Unavailable today" in estado["trader_investment_plan"]
    assert "RuntimeError" in g.camada["simulacao"]["erro"] and nota == "Buy"

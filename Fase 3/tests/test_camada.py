"""
Testes da camada academica (camada.py) e dos pedidos que a recebem (checagem.py e
niveis.py). Sem rede, sem modelo.
"""
from pathlib import Path

import pytest

import camada
import checagem
import niveis

PASTA = Path(__file__).resolve().parent.parent
PROPOSTA_BUY = ("**Action**: Buy\n\n**Reasoning**: r\n\n**Entry Price**: 101.5\n\n"
                "**Stop Loss**: 96.0\n\n**Position Sizing**: not provided\n\n"
                "FINAL TRANSACTION PROPOSAL: **BUY**")


# ------------------------------------------------------------------ ficha
def test_ficha_oficial_tem_versao_temas_papeis_e_referencias():
    f = camada.carregar_ficha(PASTA)
    assert f["versao"] == "F3-v3" and len(f["sha"]) == 12
    texto = f["texto"]
    for tema in ("THEME A", "THEME B", "THEME C", "THEME D", "THEME E", "ROLE EMPHASIS"):
        assert tema in texto
    for papel in ("Market Analyst", "Fundamentals Analyst", "News Analyst", "Sentiment Analyst",
                  "Bull Researcher", "Bear Researcher", "Research Manager", "Trader",
                  "Aggressive Risk Analyst", "Neutral Risk Analyst",
                  "Conservative Risk Analyst", "Portfolio Manager"):
        assert f"- {papel}:" in texto, papel
    for autor in ("Jegadeesh and Titman, 1993", "Moskowitz, Ooi and Pedersen, 2012",
                  "Brock, Lakonishok and LeBaron, 1992", "Lehmann, 1990", "Jegadeesh, 1990",
                  "Chan, 2003", "Novy-Marx, 2013", "Fama and French (2015)", "Hamilton's (1989)",
                  "Jorion, 2007", "Glasserman, 2004", "Kaminski and Lo, 2014",
                  "Markowitz, 1952", "Kahneman and Tversky, 1979", "Shefrin and Statman, 1985",
                  "Klein, 2007", "McLean and Pontiff, 2016"):
        assert autor in texto, autor
    assert "2 to 5 trading days" in texto
    # regras acrescentadas na F3-v2, depois do ensaio real de 26/10/2026
    assert "missing data, not evidence that there was no news" in texto      # GOOGL
    assert "A scheduled earnings release is public news" in texto
    assert 'the panel line "next earnings release"' in texto
    assert "between 2 and 5, never in months" in texto                      # META
    assert "tag them in your report when they apply" in texto               # Sentimento
    # regras acrescentadas na F3-v3, depois das rodadas de 26 e 27/10/2026
    assert "is NOT Theme A, even when it is called momentum" in texto        # TSLA
    assert "not a forecast of this trade's edge" in texto                     # Monte Carlo
    assert "never describe the risk as eliminated or fully mitigated" in texto
    assert "the Portfolio Manager confirms or cancels it" in texto
    assert "give both a stop-loss and a price target (the Price Target field)" in texto
    assert "differs from the Research Manager's recommendation" in texto     # Trader x Gerente
    assert "state which of the two you follow and why" in texto
    assert "**" not in texto and "{" not in texto            # nada que confunda os prompts
    assert f["palavras"] < 1500                               # ficha curta (cabe bem no prompt)


def test_ficha_alterada_muda_o_codigo(tmp_path):
    (tmp_path / "materiais").mkdir()
    arq = tmp_path / "materiais" / "ficha_academica.md"
    arq.write_text("(Phase 3 of the experiment, version X1) texto", encoding="utf-8")
    a = camada.carregar_ficha(tmp_path)
    arq.write_text("(Phase 3 of the experiment, version X1) texto novo", encoding="utf-8")
    b = camada.carregar_ficha(tmp_path)
    assert a["versao"] == b["versao"] == "X1" and a["sha"] != b["sha"]
    arq.write_text("   ", encoding="utf-8")
    with pytest.raises(ValueError):
        camada.carregar_ficha(tmp_path)
    arq.unlink()
    with pytest.raises(FileNotFoundError):
        camada.carregar_ficha(tmp_path)


# ------------------------------------------------------------------ temas
def test_contagem_de_temas_nas_formas_vistas_no_ensaio_real():
    # formas copiadas das respostas do Gemini no ensaio de 26/10/2026
    casos = {
        "[Theme A]": "A",
        "[ Tema B ]": "B",
        "[Theme A, Theme C]": "AC",
        "[Tema A, Tema B, Tema C, Tema D]": "ABCD",
        "[Theme B e Theme D]": "BD",
        "(Temas A e B)": "AB",
        "(Market Analyst - Themes A & B)": "AB",
        "conforme o Tema B, a queda tende a reverter": "B",
        "Segundo a **Tema B**, movimentos extremos": "B",
        "O *Theme B* nos ensina": "B",
        "Temas D/E": "DE",
        "Temas A, B e C": "ABC",
    }
    for texto, esperado in casos.items():
        contagem = camada.contar_temas(texto)
        obtido = "".join(t * contagem[t] for t in "ABCDE")
        assert obtido == esperado, texto


def test_contagem_de_temas_nao_conta_falsos_positivos():
    for texto in ("o tema a ser discutido", "o sistema A do banco", "Tema E-commerce",
                  "Theme Analyst", "[Theme F]", "the theme of the day", "Tema D e Estrategia"):
        contagem = camada.contar_temas(texto)
        esperado = 1 if texto == "Tema D e Estrategia" else 0
        assert sum(contagem.values()) == esperado, texto


def test_contagem_nao_inclui_o_texto_da_simulacao_escrito_pelo_codigo():
    plano = ("Compra pelo [Theme A].\n\nFINAL TRANSACTION PROPOSAL: **BUY**\n\n"
             "ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL (Theme D; computed by code, not by "
             "an agent)\n- Probability of hitting the stop [Theme D]: 30%")
    assert camada.contar_temas(plano) == {"A": 1, "B": 0, "C": 0, "D": 0, "E": 0}


def test_temas_por_agente_sem_contar_duas_vezes_o_debate():
    relatorios = {
        "market_report": "alta [Theme A] e risco [ Theme D ]",
        "investment_debate_state": {"history": "Bull: [Theme A]\nBear: [Theme B]",
                                    "bull_history": "Bull: [Theme A]",
                                    "bear_history": "Bear: [Theme B]",
                                    "current_response": "Bear: [Theme B]"},
        "trader_investment_plan": "stop pelo ATR [Theme D]\n\nACADEMIC SIMULATION OF THE "
                                  "TRADER'S PROPOSAL (Theme D; computed by code)",
        "risk_debate_state": {"history": "Conservador: [Theme E]",
                              "conservative_history": "Conservador: [Theme E]",
                              "current_conservative_response": "Conservador: [Theme E]"},
        "final_trade_decision": "pre-mortem [Theme E] e [Theme F] (nao existe)",
    }
    por_agente = camada.temas_por_agente(relatorios)
    assert [n for n, _ in camada.TEXTOS_POR_AGENTE] == list(por_agente)   # os 12, nessa ordem
    assert len(por_agente) == 12
    assert por_agente["market_analyst"] == {"A": 1, "B": 0, "C": 0, "D": 1, "E": 0}
    assert por_agente["bull_researcher"]["A"] == 1 and por_agente["bear_researcher"]["B"] == 1
    assert por_agente["trader"]["D"] == 1                  # a simulacao do codigo nao conta
    assert por_agente["conservative_risk"]["E"] == 1 and por_agente["portfolio_manager"]["E"] == 1
    total = camada.somar_temas(por_agente)
    assert total == {"A": 2, "B": 1, "C": 0, "D": 2, "E": 2}
    assert camada.contagem_em_texto(total) == "A=2;B=1;C=0;D=2;E=2"


def test_debate_sem_historicos_por_lado_entra_uma_vez():
    relatorios = {"investment_debate_state": {"history": "Bull: [Theme A]\nBear: [Theme B]"}}
    por_agente = camada.temas_por_agente(relatorios)
    assert por_agente["investment_debate"] == {"A": 1, "B": 1, "C": 0, "D": 0, "E": 0}
    assert por_agente["bull_researcher"] is None and por_agente["bear_researcher"] is None
    assert camada.somar_temas(por_agente)["A"] == 1
    # historico de um lado incompleto: tambem vale o "history", sem contar duas vezes
    relatorios["investment_debate_state"]["bull_history"] = "Bull: [Theme A]"
    por_agente = camada.temas_por_agente(relatorios)
    assert camada.somar_temas(por_agente) == {"A": 1, "B": 1, "C": 0, "D": 0, "E": 0}
    assert por_agente["bull_researcher"] is None
    assert camada.somar_temas(camada.temas_por_agente(None)) == dict.fromkeys("ABCDE", 0)


# ------------------------------------------------------------------ trader
def test_ler_proposta_do_trader():
    assert camada.ler_proposta(PROPOSTA_BUY) == ("Buy", 96.0)
    sem_stop = PROPOSTA_BUY.replace("**Stop Loss**: 96.0", "**Stop Loss**: not provided")
    assert camada.ler_proposta(sem_stop) == ("Buy", None)
    assert camada.ler_proposta("**Action**: Hold") == ("Hold", None)
    assert camada.ler_proposta("") == (None, None)


def test_simulador_so_simula_compras():
    chamadas = []

    def simular(precos, stop=None, alvo=None, semente=0):
        chamadas.append((precos, stop, alvo, semente))
        return {"stop": stop, "alvo": alvo, "var95": 40.0}

    def texto(res, acao):
        return f"SIM {acao} {res}"
    sim = camada.criar_simulador("PRECOS", "NVDA", "2026-10-23", simular, texto, semente=9)
    t, dados = sim(PROPOSTA_BUY)
    assert chamadas == [("PRECOS", 96.0, None, 9)] and dados["simulou"] and dados["var95"] == 40.0
    assert t.startswith("SIM Buy")
    t2, dados2 = sim("**Action**: Sell")
    assert dados2 == {"acao_trader": "Sell", "simulou": False} and t2 == "SIM Sell None"
    assert len(chamadas) == 1
    # com o alvo do Trader (camada F3-c2) a simulacao usa stop E alvo
    com_alvo = PROPOSTA_BUY.replace("FINAL TRANSACTION", "**Price Target**: 104.5\n\nFINAL TRANSACTION")
    sim(com_alvo)
    assert chamadas[-1] == ("PRECOS", 96.0, 104.5, 9)


def test_ler_alvo_do_trader_ignora_o_texto_da_simulacao():
    assert camada.ler_alvo(PROPOSTA_BUY) is None
    assert camada.ler_alvo(PROPOSTA_BUY + "\n\n**Price Target**: 1,104.5") == 1104.5
    assert camada.ler_alvo("**Price Target**: not provided") is None
    texto_sim = "ACADEMIC SIMULATION OF THE TRADER'S PROPOSAL\n**Price Target**: 50"
    assert camada.ler_alvo(PROPOSTA_BUY + "\n\n" + texto_sim) is None


def test_formulario_do_trader_com_alvo_e_texto_com_a_linha_do_alvo():
    from tradingagents.agents import schemas as s
    Classe = camada.proposta_com_alvo(s.TraderProposal)
    p = Classe(action="Buy", reasoning="r", stop_loss="96", price_target="$104.50")
    assert issubclass(Classe, s.TraderProposal) and p.price_target == 104.5
    assert Classe(action="Buy", reasoning="r", price_target="10%").price_target is None
    texto = camada.render_com_alvo(s.render_trader_proposal)(p)
    assert "**Price Target**: 104.5\n\nFINAL TRANSACTION PROPOSAL: **BUY**" in texto
    assert camada.ler_proposta(texto) == ("Buy", 96.0) and camada.ler_alvo(texto) == 104.5
    sem = camada.render_com_alvo(s.render_trader_proposal)(s.TraderProposal(action="Hold",
                                                                            reasoning="r"))
    assert "**Price Target**: not provided" in sem


def test_no_do_sentimento_recebe_a_instrucao_no_fim_e_desfaz_a_troca():
    import tradingagents.agents.analysts.sentiment_analyst as sent
    original = sent._build_system_message
    vistos = []

    def no_oficial(state):
        vistos.append(sent._build_system_message(
            ticker="NVDA", start_date="a", end_date="b", news_block="n",
            stocktwits_block="s", reddit_block="r"))
        return {"sentiment_report": "ok"}

    class ComCamada:
        camada = {"bloco": "FICHA"}

    class SemCamada:
        camada = {}
    assert camada.envolver_sentimento(no_oficial, ComCamada)({}) == {"sentiment_report": "ok"}
    assert vistos[-1].endswith(camada.INSTRUCAO_SENTIMENTO)
    assert sent._build_system_message is original
    camada.envolver_sentimento(no_oficial, SemCamada)({})
    assert camada.INSTRUCAO_SENTIMENTO not in vistos[-1]

    def quebra(state):
        sent._build_system_message(ticker="X", start_date="a", end_date="b", news_block="",
                                   stocktwits_block="", reddit_block="")
        raise RuntimeError("falhou")
    with pytest.raises(RuntimeError):
        camada.envolver_sentimento(quebra, ComCamada)({})
    assert sent._build_system_message is original           # desfeita mesmo com erro


def test_no_do_trader_envolvido():
    class Grafo:
        camada = {"simulador": lambda plano: ("SIMULACAO", {"simulou": True})}

    no = camada.envolver_trader(lambda s: {"trader_investment_plan": PROPOSTA_BUY,
                                           "messages": ["x"]}, Grafo)
    res = no({})
    assert res["trader_investment_plan"] == PROPOSTA_BUY + "\n\nSIMULACAO"
    assert res["messages"][0].content == res["trader_investment_plan"]
    assert Grafo.camada["simulacao"] == {"simulou": True}

    class SemCamada:
        camada = {}
    original = {"trader_investment_plan": PROPOSTA_BUY}
    assert camada.envolver_trader(lambda s: original, SemCamada)({}) is original


# ------------------------------------------------------------------ pedidos
def test_checagem_leva_a_camada_antes_das_noticias():
    noite = {"data_analise": "2026-10-22", "resumo": {"nota": "Buy"}, "relatorios": {}}
    msgs = checagem.montar_mensagens("AAPL", noite, "NOTICIAS", 100.0, 101.0, "agora",
                                     contexto_academico="FICHA E PAINEL")
    usuario = msgs[1]["content"]
    assert "FICHA E PAINEL" in usuario
    assert usuario.index("FICHA E PAINEL") < usuario.index("News since last night")
    sem = checagem.montar_mensagens("AAPL", noite, "NOTICIAS", 100.0, 101.0, "agora")
    assert "Academic framework" not in sem[1]["content"]


def test_checar_repassa_a_camada():
    vistos = []

    def chamar(mensagens):
        vistos.append(mensagens[1]["content"])
        return checagem.ChecagemManha(fato_relevante=False, motivo="nada")
    noite = {"data_analise": "2026-10-22", "resumo": {"nota": "Buy"}, "relatorios": {}}
    res = checagem.checar("AAPL", noite, "N", 100.0, 100.5, "agora", chamar,
                          contexto_academico="CAMADA")
    assert res["relevante"] is False and "CAMADA" in vistos[0]


def test_pergunta_de_niveis_leva_a_camada():
    msgs = niveis.montar_mensagens("AAPL", 200.0, {"market_report": "m"}, 190.0, None,
                                   contexto_academico="CAMADA ACADEMICA")
    assert "CAMADA ACADEMICA" in msgs[1]["content"]
    vistos = []

    def chamar(mensagens):
        vistos.append(mensagens[1]["content"])
        return niveis.NiveisPropostos(price_target=220.0)
    res = niveis.completar_niveis("AAPL", 200.0, {}, 190.0, None, chamar,
                                  contexto_academico="CAMADA")
    assert res["alvo"] == 220.0 and "CAMADA" in vistos[0]

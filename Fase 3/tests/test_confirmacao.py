"""
Testes da confirmacao do Gestor com a simulacao da ordem exata (confirmacao.py, camada
F3-c2) e dos textos novos da simulacao. Sem rede, sem modelo.
"""
from types import SimpleNamespace

import confirmacao
import decisao
import simulacao

SIM = {"caminhos": 10000, "dias": 5, "preco_ref": 407.46, "stop": 378.5, "alvo": 432.0,
       "prob_stop": 0.2162, "prob_alvo": 0.3135, "var95": 76.4, "cvar95": 86.2,
       "resultado_medio": -0.22, "faixa": [371.4, 407.0, 448.6],
       "prob_queda": {0.02: 0.73, 0.04: 0.52, 0.06: 0.31},
       "prob_alta": {0.02: 0.71, 0.04: 0.50, 0.06: 0.32}}
RELATORIOS = {"investment_plan": "**Recommendation**: Hold",
              "trader_investment_plan": "**Action**: Buy\n\n**Stop Loss**: 378.5",
              "final_trade_decision": "**Rating**: Buy\n\n**Price Target**: 432.0"}


def test_ler_decisao():
    assert confirmacao.ler_decisao("CONFIRM") == "CONFIRM"
    assert confirmacao.ler_decisao(" confirmar ") == "CONFIRM"
    assert confirmacao.ler_decisao("Cancel.") == "CANCEL"
    assert confirmacao.ler_decisao("CANCELAR") == "CANCEL"
    assert confirmacao.ler_decisao("talvez") is None and confirmacao.ler_decisao(None) is None


def test_pedido_mostra_a_ordem_exata_e_o_plano_do_gerente():
    msgs = confirmacao.montar_mensagens("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM,
                                        contexto_academico="FICHA E PAINEL")
    sistema, usuario = msgs[0]["content"], msgs[1]["content"]
    assert "BUY TSLA" in sistema and "CONFIRM" in sistema and "CANCEL" in sistema
    assert "cannot change the stop or the target" in sistema
    assert "Instrument: TSLA." in usuario
    assert "**Recommendation**: Hold" in usuario and "FICHA E PAINEL" in usuario
    assert "ACADEMIC SIMULATION OF THE EXACT ORDER" in usuario
    assert "Order stop 378.50 (-7.1% from the last close)" in usuario
    assert "Order target 432.00 (+6.0% from the last close)" in usuario
    assert "probability of hitting the stop 22%, of reaching the target 31%" in usuario
    assert "US$ 60 gained at the target versus US$ 71 lost at the stop" in usuario
    assert "not a forecast of this trade's edge" in usuario
    assert "stop does not cap the loss" in usuario
    assert "differed from the Research Manager's recommendation" in usuario
    assert "Pre-mortem" in usuario


def test_pedido_sem_simulacao_avisa_que_esta_indisponivel():
    usuario = confirmacao.montar_mensagens("TSLA", 407.46, RELATORIOS, 378.5, 432.0,
                                           None)[1]["content"]
    assert "Unavailable today" in usuario and "do not guess" in usuario


def test_confirmar_confirma_cancela_e_falha():
    def resposta(decisao_txt):
        return lambda msgs: confirmacao.ConfirmacaoGestor(decision=decisao_txt,
                                                          reasoning="  ok  [Theme D] ")
    r = confirmacao.confirmar("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM, resposta("CONFIRM"))
    assert r["decisao"] == "CONFIRM" and r["motivo"] == "ok [Theme D]" and r["chamou"]
    r = confirmacao.confirmar("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM, resposta("CANCEL"))
    assert r["decisao"] == "CANCEL" and "CANCELOU" in r["nota"]
    r = confirmacao.confirmar("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM, lambda m: None)
    assert r["decisao"] is None and "sem resposta" in r["nota"]

    def quebra(msgs):
        raise TimeoutError("gemini")
    r = confirmacao.confirmar("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM, quebra)
    assert r["decisao"] is None and "TimeoutError" in r["nota"]
    estranha = lambda m: SimpleNamespace(decision="talvez", reasoning="x")  # noqa: E731
    r = confirmacao.confirmar("TSLA", 407.46, RELATORIOS, 378.5, 432.0, SIM, estranha)
    assert r["decisao"] is None and "ilegivel" in r["nota"]


def test_chamador_usa_saida_estruturada_e_tenta_de_novo():
    from langchain_core.runnables import RunnableLambda
    respostas = [None, confirmacao.ConfirmacaoGestor(decision="CANCEL", reasoning="r")]

    class Modelo:
        def with_structured_output(self, schema, **k):
            assert schema is confirmacao.ConfirmacaoGestor
            return RunnableLambda(lambda e: respostas.pop(0))
    chamar = confirmacao.criar_chamador(Modelo(), tentativas=2)
    assert chamar([{"role": "user", "content": "x"}]).decision == "CANCEL"


# ------------------------------------------------------------ textos da simulacao
def test_texto_da_proposta_mostra_o_alvo_e_a_leitura_correta_da_media():
    t = simulacao.texto_proposta(SIM, "Buy")
    assert "Proposed stop 378.50" in t and "Proposed target 432.00 (+6.0%" in t
    assert "probability of reaching it within 5 days 31%" in t
    assert "neither the stop nor the target is reached (exit at the close of day 5): 47%" in t
    assert "not a forecast of this trade's edge" in t and "**" not in t
    sem_alvo = simulacao.texto_proposta(dict(SIM, alvo=None, prob_alvo=None), "Buy")
    assert "No target was proposed" in sem_alvo
    ordem = simulacao.texto_ordem(SIM)
    assert ordem.startswith("ACADEMIC SIMULATION OF THE EXACT ORDER") and "Order stop" in ordem


# ------------------------------------------------------------ alvo do Trader
def test_alvo_do_gestor_vale_e_o_do_trader_completa():
    trader = "**Action**: Buy\n\n**Stop Loss**: 378.5\n\n**Price Target**: 430.0"
    gestor = "**Rating**: Buy\n\n**Price Target**: 432.0"
    r = decisao.extrair_decisao({"trader_investment_plan": trader,
                                 "final_trade_decision": gestor}, "Buy")
    assert r["alvo"] == 432.0 and r["alvo_origem"] == "gestor"
    r = decisao.extrair_decisao({"trader_investment_plan": trader,
                                 "final_trade_decision": "**Rating**: Buy\n\n"
                                                         "**Price Target**: not provided"},
                                "Buy")
    assert r["alvo"] == 430.0 and r["alvo_origem"] == "trader"
    r = decisao.extrair_decisao({"trader_investment_plan": "**Action**: Buy",
                                 "final_trade_decision": ""}, "Buy")
    assert r["alvo"] is None and r["alvo_origem"] is None

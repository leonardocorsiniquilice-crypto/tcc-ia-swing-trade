"""
Testes offline de niveis.py: pedir aos agentes o stop/alvo que faltarem.
O modelo e substituido por uma funcao de mentira: nada de rede nem de chave.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from niveis import (  # noqa: E402
    NiveisPropostos,
    _numero_positivo,
    completar_niveis,
    criar_chamador,
    montar_mensagens,
)

RELATORIOS = {"market_report": "RELATORIO-TECNICO", "investment_plan": "PLANO-DO-GERENTE",
              "trader_investment_plan": "PLANO-DO-TRADER",
              "final_trade_decision": "DECISAO-DO-GESTOR"}


class Chamador:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.mensagens = resposta, erro, []

    def __call__(self, mensagens):
        self.mensagens.append(mensagens)
        if self.erro:
            raise self.erro
        return self.resposta


# ----------------------------------------------------------- numeros
@pytest.mark.parametrize("valor,esperado", [
    ("$361.00", 361.0), ("1,215.50", 1215.5), (361, 361.0), (" 12 ", 12.0),
    (0, None), (-5, None), ("abc", None), (None, None), (True, None), ("", None)])
def test_numero_positivo(valor, esperado):
    assert _numero_positivo(valor) == esperado


def test_modelo_limpa_os_numeros():
    n = NiveisPropostos(stop_loss="$172.5", price_target="-3", reasoning="ok")
    assert n.stop_loss == 172.5 and n.price_target is None


def test_modelo_aceita_tudo_vazio():
    n = NiveisPropostos()
    assert n.stop_loss is None and n.price_target is None and n.reasoning == ""


# ---------------------------------------------------------- mensagens
def test_mensagem_pede_so_o_que_falta_e_leva_os_relatorios():
    m = montar_mensagens("TSLA", 400.0, RELATORIOS, None, 430.0)
    sistema, usuario = m[0]["content"], m[1]["content"]
    assert m[0]["role"] == "system" and m[1]["role"] == "user"
    assert "Provide ONLY these missing fields: stop_loss." in usuario
    assert "Price Target = 430.0 (already set by the team: keep it)" in usuario
    for texto in ("RELATORIO-TECNICO", "PLANO-DO-GERENTE", "PLANO-DO-TRADER",
                  "DECISAO-DO-GESTOR", "TSLA", "400.00"):
        assert texto in usuario
    assert "Do not call external tools" in sistema
    assert "2 to 5 trading days" in sistema          # mesmo horizonte das Fases 1 e 3
    assert "must be below 398.00" in usuario and "above 402.00" in usuario


def test_mensagem_pede_os_dois_quando_faltam_os_dois():
    usuario = montar_mensagens("TSLA", 385.0, RELATORIOS, None, None)[1]["content"]
    assert "stop_loss, price_target" in usuario and "already set" not in usuario


def test_mensagem_ignora_relatorio_vazio():
    usuario = montar_mensagens("TSLA", 385.0, {"market_report": None}, None, None)[1]["content"]
    assert "Technical Market Report" not in usuario


# --------------------------------------------------------- completar
def test_niveis_completos_nao_chamam_o_modelo():
    c = Chamador()
    r = completar_niveis("TSLA", 385.0, RELATORIOS, 360.0, 430.0, c)
    assert c.mensagens == [] and r["chamou"] is False
    assert (r["stop"], r["alvo"]) == (360.0, 430.0)
    assert (r["stop_fonte"], r["alvo_fonte"]) == ("fluxo_oficial", "fluxo_oficial")


def test_falta_o_stop_so_ele_e_preenchido():
    c = Chamador(NiveisPropostos(stop_loss=355.0, price_target=999.0, reasoning="x"))
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, 430.0, c)
    assert len(c.mensagens) == 1 and r["chamou"] is True
    assert r["stop"] == 355.0 and r["stop_fonte"] == "pedido_extra"
    assert r["alvo"] == 430.0 and r["alvo_fonte"] == "fluxo_oficial"   # nunca troca o da equipe


def test_falta_o_alvo_so_ele_e_preenchido():
    c = Chamador(NiveisPropostos(stop_loss=1.0, price_target=440.0))
    r = completar_niveis("TSLA", 385.0, RELATORIOS, 360.0, None, c)
    assert r["stop"] == 360.0 and r["stop_fonte"] == "fluxo_oficial"
    assert r["alvo"] == 440.0 and r["alvo_fonte"] == "pedido_extra"


def test_faltam_os_dois():
    c = Chamador(NiveisPropostos(stop_loss=355.0, price_target=440.0))
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, None, c)
    assert (r["stop"], r["alvo"]) == (355.0, 440.0)
    assert (r["stop_fonte"], r["alvo_fonte"]) == ("pedido_extra", "pedido_extra")
    assert "completou" in r["nota"]


def test_resposta_incompleta_deixa_faltando():
    c = Chamador(NiveisPropostos(stop_loss=355.0))
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, None, c)
    assert r["stop"] == 355.0 and r["alvo"] is None and r["alvo_fonte"] == ""
    assert "alvo" in r["nota"]


def test_sem_resposta_nao_inventa_nada():
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, 430.0, Chamador(None))
    assert r["stop"] is None and r["alvo"] == 430.0 and r["chamou"] is True
    assert "sem resposta" in r["nota"]


def test_erro_do_modelo_e_tolerado():
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, None,
                         Chamador(erro=RuntimeError("429 quota")))
    assert r["stop"] is None and r["alvo"] is None and "falhou" in r["nota"]
    assert "quota" not in r["nota"]          # a mensagem do erro nao vaza para o registro


def test_resposta_de_tipo_estranho_e_tolerada():
    r = completar_niveis("TSLA", 385.0, RELATORIOS, None, None,
                         Chamador(SimpleNamespace(stop_loss="$355", price_target="oi")))
    assert r["stop"] == 355.0 and r["alvo"] is None


# ----------------------------------------------------------- chamador
def _chamador_com(monkeypatch, respostas):
    """criar_chamador usando funcoes oficiais de mentira; devolve (chamar, contagem)."""
    import tradingagents.agents.structured as oficial
    contagem = {"bind": 0, "invoke": 0}

    def bind(llm, esquema, nome):
        contagem["bind"] += 1
        contagem["esquema"] = esquema
        return "estruturado"

    def invoke(estruturado, prompt, nome):
        contagem["invoke"] += 1
        assert estruturado == "estruturado"
        return respostas.pop(0)

    monkeypatch.setattr(oficial, "bind_structured", bind)
    monkeypatch.setattr(oficial, "invoke_structured", invoke)
    return contagem


def test_chamador_usa_a_tecnica_oficial(monkeypatch):
    pytest.importorskip("tradingagents.agents.structured")
    proposta = NiveisPropostos(stop_loss=1.0)
    contagem = _chamador_com(monkeypatch, [proposta])
    assert criar_chamador(object())([{"role": "user", "content": "x"}]) is proposta
    assert contagem["esquema"] is NiveisPropostos and contagem["invoke"] == 1


def test_chamador_tenta_de_novo_uma_vez(monkeypatch):
    pytest.importorskip("tradingagents.agents.structured")
    proposta = NiveisPropostos(stop_loss=1.0)
    contagem = _chamador_com(monkeypatch, [None, proposta])
    assert criar_chamador(object(), tentativas=2)([]) is proposta
    assert contagem["invoke"] == 2


def test_chamador_desiste_depois_das_tentativas(monkeypatch):
    pytest.importorskip("tradingagents.agents.structured")
    contagem = _chamador_com(monkeypatch, [None, None, None])
    assert criar_chamador(object(), tentativas=2)([]) is None
    assert contagem["invoke"] == 2

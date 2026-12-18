"""
Testes offline de decisao.py. Nao usam rede, chave, Alpaca nem modelo.

Os textos de exemplo sao gerados pelas funcoes de formatacao do proprio
TradingAgents (render_trader_proposal e render_pm_decision), para garantir que
lemos exatamente o formato que o codigo oficial escreve.

Como rodar (na pasta da Fase 3, com o ambiente virtual ativo):
    pip install pytest
    python -m pytest tests -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from decisao import extrair_decisao  # noqa: E402

schemas = pytest.importorskip("tradingagents.agents.schemas")


def _estado(proposta: dict, decisao: dict) -> dict:
    return {
        "trader_investment_plan": schemas.render_trader_proposal(
            schemas.TraderProposal(**proposta)),
        "final_trade_decision": schemas.render_pm_decision(
            schemas.PortfolioDecision(**decisao)),
    }


PROPOSTA_COMPLETA = dict(action="Buy", reasoning="Tendencia de alta.",
                         entry_price=215.5, stop_loss=198.0,
                         position_sizing="5% of portfolio")
DECISAO_COMPLETA = dict(rating="Overweight", executive_summary="Comprar.",
                        investment_thesis="Tese.", price_target=260.0,
                        time_horizon="2-4 weeks")


def test_leitura_completa():
    r = extrair_decisao(_estado(PROPOSTA_COMPLETA, DECISAO_COMPLETA), "Overweight")
    assert r["nota"] == "Overweight"
    assert r["revisar"] is False
    assert r["acao_trader"] == "Buy"
    assert r["entrada"] == 215.5
    assert r["stop"] == 198.0
    assert r["alvo"] == 260.0
    assert r["prazo"] == "2-4 weeks"


def test_campos_opcionais_ausentes_viram_none():
    proposta = dict(action="Hold", reasoning="Sem sinal claro.")
    decisao = dict(rating="Hold", executive_summary="Esperar.",
                   investment_thesis="Tese.")
    r = extrair_decisao(_estado(proposta, decisao), "Hold")
    assert r["entrada"] is None
    assert r["stop"] is None
    assert r["alvo"] is None
    assert r["prazo"] is None
    assert r["acao_trader"] == "Hold"


def test_numero_inteiro_e_grande():
    proposta = dict(PROPOSTA_COMPLETA, entry_price=1200, stop_loss=1100)
    decisao = dict(DECISAO_COMPLETA, price_target=1500)
    r = extrair_decisao(_estado(proposta, decisao), "Buy")
    assert (r["entrada"], r["stop"], r["alvo"]) == (1200.0, 1100.0, 1500.0)


def test_valores_nao_positivos_viram_none():
    proposta = dict(PROPOSTA_COMPLETA, stop_loss=0)
    r = extrair_decisao(_estado(proposta, DECISAO_COMPLETA), "Buy")
    assert r["stop"] is None


def test_nota_review_nao_e_operavel():
    r = extrair_decisao(_estado(PROPOSTA_COMPLETA, DECISAO_COMPLETA), "REVIEW")
    assert r["revisar"] is True


def test_nota_vazia_vira_review():
    r = extrair_decisao(_estado(PROPOSTA_COMPLETA, DECISAO_COMPLETA), "")
    assert r["nota"] == "REVIEW" and r["revisar"] is True


def test_estado_vazio_nao_quebra():
    r = extrair_decisao({}, "Hold")
    assert r["acao_trader"] is None
    assert r["stop"] is None and r["alvo"] is None and r["entrada"] is None


def test_estado_none_nao_quebra():
    r = extrair_decisao(None, "REVIEW")
    assert r["revisar"] is True

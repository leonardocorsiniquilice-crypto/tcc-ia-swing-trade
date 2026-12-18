"""Testes offline de horizonte.py (horizonte de 2 a 5 pregoes, igual as Fases 1 e 3)."""
import sys
from pathlib import Path

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from horizonte import (  # noqa: E402
    TEXTO_FIXO,
    VERSAO,
    bloco,
    classe_com_horizonte,
    linha_posicao,
    pregoes_desde,
    registro,
)
from licao_semanal import classe_com_licao  # noqa: E402

DIAS = ["2026-10-23", "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30"]


def test_texto_igual_ao_da_ficha_da_fase_3():
    # mesmas frases da ficha F3-v3 (Fase 3), para que so o material academico difira
    for frase in (
        "This team trades the stock as a SWING TRADE: a position is held for 2 to 5 trading "
        "days (at most about one week).",
        "When an open position reaches 5 trading days, the team must re-evaluate it explicitly "
        "and decide whether to keep it or close it (a Sell or Underweight rating closes it).",
        "Each buy is a fixed US$ 1,000 with a mandatory stop-loss and price target.",
        "reports the time horizon in trading days, between 2 and 5, never in months.",
    ):
        assert frase in TEXTO_FIXO
    assert VERSAO in TEXTO_FIXO


def test_pregoes_contam_o_dia_da_compra():
    assert pregoes_desde(DIAS, "2026-10-29", "2026-10-29", incluir_hoje=True) == 1
    assert pregoes_desde(DIAS, "2026-10-23", "2026-10-29", incluir_hoje=True) == 5
    assert pregoes_desde(DIAS, "2026-10-23", "2026-10-29", incluir_hoje=False) == 4
    assert pregoes_desde(DIAS, "2026-10-26", "2026-10-30", incluir_hoje=False) == 4
    assert pregoes_desde(DIAS, None, "2026-10-29", incluir_hoje=True) is None


def test_linha_da_posicao():
    assert linha_posicao("AAPL", 0, None) == "Open position in AAPL: none."
    assert "held for 4 trading day(s)." in linha_posicao("AAPL", 3, 4)
    assert "re-evaluate" not in linha_posicao("AAPL", 3, 4)
    assert "re-evaluate explicitly" in linha_posicao("AAPL", 3, 5)
    assert "unknown number" in linha_posicao("AAPL", 3, None)


def test_bloco_e_registro():
    b = bloco("TSLA", 2, 3)
    assert b.startswith(TEXTO_FIXO) and b.endswith("held for 3 trading day(s).")
    assert registro(b, 3) == {"versao": VERSAO, "pregoes_posicao": 3, "texto": b}


class Oficial:
    def resolve_instrument_context(self, ticker, asset_type="stock", trade_date=None):
        return f"OFICIAL {ticker}"


def test_ordem_no_contexto_oficial_horizonte_licao():
    G = classe_com_licao(classe_com_horizonte(Oficial))
    g = G()
    assert g.resolve_instrument_context("AAPL") == "OFICIAL AAPL"        # sem blocos = oficial
    g.horizonte_bloco = "HORIZONTE"
    assert g.resolve_instrument_context("AAPL") == "OFICIAL AAPL\n\nHORIZONTE"
    g.licao_bloco = "LICAO"
    assert g.resolve_instrument_context("AAPL") == "OFICIAL AAPL\n\nHORIZONTE\n\nLICAO"

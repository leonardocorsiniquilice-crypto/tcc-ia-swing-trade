"""
Testes offline das regras da decisao -> ordem (ordens.py). Sem rede, sem chave.
Cobre: compra de US$ 1.000, stop e alvo OBRIGATORIOS, venda, e todos os "nao opero".
"""
import sys
from pathlib import Path

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from ordens import (  # noqa: E402
    VALOR_POSICAO_PADRAO,
    acao_da_nota,
    aplicar_plano,
    planejar_ordem,
    precisa_de_niveis,
)


def dec(nota="Buy", stop=360.0, alvo=430.0, revisar=False):
    return {"nota": nota, "revisar": revisar, "acao_trader": "Buy", "entrada": None,
            "stop": stop, "alvo": alvo, "prazo": "3-6 months"}


# ----------------------------------------------------------- nota -> acao
@pytest.mark.parametrize("nota,esperado", [
    ("Buy", "BUY"), ("Overweight", "BUY"), ("buy", "BUY"), (" OVERWEIGHT ", "BUY"),
    ("Hold", "HOLD"), ("Underweight", "SELL"), ("Sell", "SELL"),
    ("REVIEW", None), ("", None), (None, None), ("Strong Buy", None),
])
def test_acao_da_nota(nota, esperado):
    assert acao_da_nota(nota) == esperado


def test_valor_padrao_e_mil_dolares():
    assert VALOR_POSICAO_PADRAO == 1000.0


# ---------------------------------------------------------------- compra
def test_compra_de_mil_dolares_com_stop_e_alvo():
    p = planejar_ordem(dec("Buy"), 0, 0, 385.0)
    assert p["status"] == "PLANEJADA" and p["executar"] and p["acao"] == "BUY"
    assert p["qty"] == 2                      # 1000 // 385
    assert p["stop"] == 360.0 and p["alvo"] == 430.0
    assert p["classe"] == "bracket"
    assert p["risco_retorno"] == 1.8          # (430-385)/(385-360)


@pytest.mark.parametrize("preco,esperado", [(100.0, 10), (333.0, 3), (999.99, 1), (1000.0, 1)])
def test_quantidade_nunca_passa_do_valor(preco, esperado):
    p = planejar_ordem(dec("Buy", stop=preco * 0.9, alvo=preco * 1.2), 0, 0, preco)
    assert p["qty"] == esperado
    assert p["qty"] * preco <= 1000.0


def test_overweight_tambem_compra():
    assert planejar_ordem(dec("Overweight"), 0, 0, 385.0)["status"] == "PLANEJADA"


@pytest.mark.parametrize("preco,baixo,proximo", [
    (385.0, 2, 3), (520.0, 1, 2), (200.0, 5, 5), (700.0, 1, 1), (400.0, 2, 3), (330.0, 3, 3)])
def test_arredondamento_baixo_ou_proximo(preco, baixo, proximo):
    d = dec("Buy", stop=preco * 0.9, alvo=preco * 1.2)
    assert planejar_ordem(d, 0, 0, preco)["qty"] == baixo                      # padrao
    assert planejar_ordem(d, 0, 0, preco, arredondar="baixo")["qty"] == baixo
    assert planejar_ordem(d, 0, 0, preco, arredondar="proximo")["qty"] == proximo


def test_arredondamento_proximo_que_da_zero_nao_compra():
    d = dec("Buy", stop=2200.0, alvo=3000.0)
    p = planejar_ordem(d, 0, 0, 2500.0, arredondar="proximo")
    assert p["status"] == "IGNORADA_VALOR_INSUFICIENTE"


def test_valor_da_posicao_pode_mudar():
    p = planejar_ordem(dec("Buy"), 0, 0, 385.0, valor_posicao=5000.0)
    assert p["qty"] == 12                     # 5000 // 385


@pytest.mark.parametrize("stop,alvo,faltou", [
    (None, 430.0, "stop"), (360.0, None, "alvo"), (None, None, "stop e alvo")])
def test_sem_stop_ou_sem_alvo_nao_compra(stop, alvo, faltou):
    p = planejar_ordem(dec("Buy", stop=stop, alvo=alvo), 0, 0, 385.0)
    assert p["status"] == "IGNORADA_NIVEIS_AUSENTES" and not p["executar"]
    assert p["classe"] is None and faltou in p["motivo"]


@pytest.mark.parametrize("stop,alvo,trecho", [
    (390.0, 430.0, "no preco ou acima"),     # stop acima do preco
    (385.0, 430.0, "no preco ou acima"),     # stop igual ao preco
    (100.0, 430.0, "longe demais"),          # stop abaixo de 50% do preco
    (360.0, 380.0, "no preco ou abaixo"),    # alvo abaixo do preco
    (360.0, 385.0, "no preco ou abaixo"),    # alvo igual ao preco
    (360.0, 800.0, "longe demais"),          # alvo acima de 200% do preco
])
def test_niveis_sem_sentido_nao_compra(stop, alvo, trecho):
    p = planejar_ordem(dec("Buy", stop=stop, alvo=alvo), 0, 0, 385.0)
    assert p["status"] == "IGNORADA_NIVEIS_INVALIDOS" and not p["executar"]
    assert trecho in p["motivo"]


def test_valor_insuficiente_para_uma_acao():
    p = planejar_ordem(dec("Buy", stop=1400.0, alvo=1700.0), 0, 0, 1500.0)
    assert p["status"] == "IGNORADA_VALOR_INSUFICIENTE" and not p["executar"]


def test_sem_caixa_nao_compra():
    p = planejar_ordem(dec("Buy"), 0, 0, 385.0, caixa=500.0)
    assert p["status"] == "IGNORADA_SEM_CAIXA"
    assert planejar_ordem(dec("Buy"), 0, 0, 385.0, caixa=770.0)["status"] == "PLANEJADA"


def test_caixa_desconhecida_nao_trava():
    assert planejar_ordem(dec("Buy"), 0, 0, 385.0, caixa=None)["status"] == "PLANEJADA"


def test_ja_posicionado_nao_compra_mais():
    p = planejar_ordem(dec("Buy"), 5, 0, 385.0)
    assert p["status"] == "IGNORADA_JA_POSICIONADO" and not p["executar"]


def test_ordem_pendente_nao_compra_outra():
    p = planejar_ordem(dec("Buy"), 0, 1, 385.0)
    assert p["status"] == "IGNORADA_ORDEM_ABERTA" and not p["executar"]


@pytest.mark.parametrize("preco", [None, 0, -3.0])
def test_sem_preco_nao_compra(preco):
    assert planejar_ordem(dec("Buy"), 0, 0, preco)["status"] == "IGNORADA_SEM_PRECO"


def test_posicao_vendida_nao_mexe():
    p = planejar_ordem(dec("Buy"), -3, 0, 385.0)
    assert p["status"] == "IGNORADA_POSICAO_VENDIDA" and not p["executar"]
    assert planejar_ordem(dec("Sell"), -3, 0, 385.0)["status"] == "IGNORADA_POSICAO_VENDIDA"


# ----------------------------------------------------------- hold e review
def test_hold_nao_faz_nada_nem_com_posicao():
    for qtd in (0, 7):
        p = planejar_ordem(dec("Hold"), qtd, 0, 385.0)
        assert p["status"] == "HOLD" and not p["executar"] and p["acao"] == "HOLD"


def test_nota_ilegivel_nunca_opera():
    p = planejar_ordem(dec("REVIEW", revisar=True), 5, 0, 385.0)
    assert p["status"] == "IGNORADA_NOTA_ILEGIVEL" and not p["executar"]
    assert planejar_ordem(None, 0, 0, 385.0)["status"] == "IGNORADA_NOTA_ILEGIVEL"
    assert planejar_ordem(dec("Strong Buy"), 0, 0, 385.0)["status"] == "IGNORADA_NOTA_ILEGIVEL"


# ------------------------------------------------------------------ saida
@pytest.mark.parametrize("nota", ["Underweight", "Sell"])
def test_nota_de_saida_fecha_a_posicao(nota):
    p = planejar_ordem(dec(nota, None, None), 12, 0, 385.0)
    assert p["status"] == "PLANEJADA" and p["executar"] and p["acao"] == "SELL"
    assert p["qty"] == 12 and not p["cancelar_antes"] and p["classe"] is None


def test_saida_cancela_stop_e_alvo_antes():
    p = planejar_ordem(dec("Sell", None, None), 12, 2, 385.0)
    assert p["executar"] and p["cancelar_antes"] and p["qty"] == 12


def test_saida_sem_posicao_nada_a_fechar():
    p = planejar_ordem(dec("Sell", None, None), 0, 0, 385.0)
    assert p["status"] == "IGNORADA_SEM_POSICAO" and not p["executar"]


def test_saida_sem_posicao_mas_com_compra_pendente_cancela_so():
    p = planejar_ordem(dec("Sell", None, None), 0, 1, 385.0)
    assert p["executar"] and p["cancelar_antes"] and p["qty"] == 0


def test_saida_nao_depende_de_preco_nem_de_niveis():
    p = planejar_ordem(dec("Sell", None, None), 3, 0, None)
    assert p["status"] == "PLANEJADA" and p["qty"] == 3


# ------------------------------------------------------ precisa_de_niveis
@pytest.mark.parametrize("d,qtd,ordens,preco,esperado", [
    (dec("Buy", None, 430.0), 0, 0, 385.0, True),
    (dec("Buy", 360.0, None), 0, 0, 385.0, True),
    (dec("Overweight", None, None), 0, 0, 385.0, True),
    (dec("Buy"), 0, 0, 385.0, False),                    # niveis completos
    (dec("Hold", None, None), 0, 0, 385.0, False),       # nao compra
    (dec("Sell", None, None), 5, 0, 385.0, False),
    (dec("Buy", None, None), 3, 0, 385.0, False),        # ja posicionado
    (dec("Buy", None, None), 0, 1, 385.0, False),        # ordem pendente
    (dec("Buy", None, None), 0, 0, None, False),         # sem preco
    (dec("REVIEW", None, None, revisar=True), 0, 0, 385.0, False),
    (None, 0, 0, 385.0, False),
])
def test_precisa_de_niveis(d, qtd, ordens, preco, esperado):
    assert precisa_de_niveis(d, qtd, ordens, preco) is esperado


# ---------------------------------------------------------- aplicar_plano
class CorretoraFalsa:
    def __init__(self, falha_compra=None, falha_cancelar=None, falha_venda=None):
        self.chamadas = []
        self.falha_compra, self.falha_cancelar, self.falha_venda = (
            falha_compra, falha_cancelar, falha_venda)

    def comprar(self, simbolo, qty, stop, alvo):
        self.chamadas.append(("comprar", simbolo, qty, stop, alvo))
        if self.falha_compra:
            raise self.falha_compra
        return "id-compra"

    def cancelar_ordens(self, simbolo):
        self.chamadas.append(("cancelar", simbolo))
        if self.falha_cancelar:
            raise self.falha_cancelar
        return 2

    def vender(self, simbolo, qty):
        self.chamadas.append(("vender", simbolo, qty))
        if self.falha_venda:
            raise self.falha_venda
        return "id-venda"


def plano_compra():
    return planejar_ordem(dec("Buy"), 0, 0, 385.0)


def test_ensaio_nao_envia_nada():
    c = CorretoraFalsa()
    assert aplicar_plano(c, "TSLA", plano_compra(), enviar=False) == ("ENSAIO_NAO_ENVIADA", "", 0)
    assert c.chamadas == []


def test_envio_de_compra_leva_stop_e_alvo():
    c = CorretoraFalsa()
    assert aplicar_plano(c, "TSLA", plano_compra(), enviar=True) == ("ENVIADA", "id-compra", 2)
    assert c.chamadas == [("comprar", "TSLA", 2, 360.0, 430.0)]


def test_plano_sem_execucao_devolve_o_proprio_status():
    c = CorretoraFalsa()
    p = planejar_ordem(dec("Hold"), 0, 0, 385.0)
    assert aplicar_plano(c, "TSLA", p, enviar=True) == ("HOLD", "", 0)
    assert c.chamadas == []


def test_venda_cancela_depois_vende():
    c = CorretoraFalsa()
    p = planejar_ordem(dec("Sell", None, None), 12, 2, 385.0)
    assert aplicar_plano(c, "TSLA", p, enviar=True) == ("ENVIADA", "id-venda", 12)
    assert c.chamadas == [("cancelar", "TSLA"), ("vender", "TSLA", 12)]


def test_venda_simples_nao_cancela():
    c = CorretoraFalsa()
    p = planejar_ordem(dec("Sell", None, None), 12, 0, 385.0)
    aplicar_plano(c, "TSLA", p, enviar=True)
    assert c.chamadas == [("vender", "TSLA", 12)]


def test_so_cancelar_ordem_pendente():
    c = CorretoraFalsa()
    p = planejar_ordem(dec("Sell", None, None), 0, 1, 385.0)
    assert aplicar_plano(c, "TSLA", p, enviar=True) == ("ORDEM_PENDENTE_CANCELADA", "", 0)
    assert c.chamadas == [("cancelar", "TSLA")]


def test_erro_na_compra_vira_status_e_nao_levanta():
    c = CorretoraFalsa(falha_compra=RuntimeError("rejeitada pela alpaca"))
    status, ordem, qtd = aplicar_plano(c, "TSLA", plano_compra(), enviar=True)
    assert status.startswith("ERRO_AO_ENVIAR: ") and "rejeitada" in status
    assert "CANCELAR" not in status and ordem == "" and qtd == 0


def test_erro_na_venda_depois_de_cancelar_avisa_que_ficou_sem_protecao():
    c = CorretoraFalsa(falha_venda=RuntimeError("recusada"))
    p = planejar_ordem(dec("Sell", None, None), 12, 2, 385.0)
    status, _, qtd = aplicar_plano(c, "TSLA", p, enviar=True)
    assert status.startswith("ERRO_AO_ENVIAR_APOS_CANCELAR_STOP_CONFIRA_A_CONTA")
    assert qtd == 0


def test_erro_ao_cancelar_nao_tenta_vender():
    c = CorretoraFalsa(falha_cancelar=RuntimeError("falhou"))
    p = planejar_ordem(dec("Sell", None, None), 12, 2, 385.0)
    status, _, _ = aplicar_plano(c, "TSLA", p, enviar=True)
    assert status.startswith("ERRO_AO_ENVIAR")
    assert ("vender", "TSLA", 12) not in c.chamadas


def test_mensagem_de_erro_e_limitada():
    c = CorretoraFalsa(falha_compra=RuntimeError("x" * 1000))
    status, _, _ = aplicar_plano(c, "TSLA", plano_compra(), enviar=True)
    assert len(status) <= 200

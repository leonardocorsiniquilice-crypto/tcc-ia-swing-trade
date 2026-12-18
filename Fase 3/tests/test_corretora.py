"""
Testes offline de corretora.py: montagem dos pedidos e leitura da conta com um
cliente da Alpaca DE MENTIRA. Nada e enviado e nao precisa de chave.
"""
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

pytest.importorskip("alpaca.trading")
pd = pytest.importorskip("pandas")

from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce  # noqa: E402

import corretora as modulo  # noqa: E402
from corretora import Corretora, montar_pedido_compra  # noqa: E402


# --------------------------------------------------------------- pedido
def test_compra_e_bracket_gtc_com_stop_e_alvo():
    r = montar_pedido_compra("TSLA", 12, 361.004, 430.126)
    assert r.symbol == "TSLA" and r.qty == 12 and r.side == OrderSide.BUY
    assert r.order_class == OrderClass.BRACKET and r.time_in_force == TimeInForce.GTC
    assert r.stop_loss.stop_price == 361.0
    assert r.take_profit.limit_price == 430.13


def test_quantidade_vira_inteira():
    assert montar_pedido_compra("TSLA", 12.0, 361.0, 430.0).qty == 12


@pytest.mark.parametrize("stop,alvo", [(None, 430.0), (361.0, None), (None, None)])
def test_sem_stop_ou_alvo_e_recusado(stop, alvo):
    with pytest.raises(ValueError):
        montar_pedido_compra("TSLA", 12, stop, alvo)


@pytest.mark.parametrize("stop,alvo", [(430.0, 361.0), (400.0, 400.0), (0, 430.0), (-5, 430.0)])
def test_stop_precisa_ficar_abaixo_do_alvo(stop, alvo):
    with pytest.raises(ValueError):
        montar_pedido_compra("TSLA", 12, stop, alvo)


@pytest.mark.parametrize("qtd", [0, 0.4])
def test_quantidade_menor_que_uma_e_recusada(qtd):
    with pytest.raises(ValueError):
        montar_pedido_compra("TSLA", qtd, 361.0, 430.0)


def test_nao_existe_mais_pedido_sem_protecao():
    # a compra sem stop/alvo (ou so com um deles) foi removida de proposito
    with pytest.raises(TypeError):
        montar_pedido_compra("TSLA", 12, "simples")
    with pytest.raises(TypeError):
        montar_pedido_compra("TSLA", 12)


# ------------------------------------------------------ cliente de mentira
class TradingFalso:
    def __init__(self):
        self.enviadas, self.canceladas = [], []
        self.abertas = [SimpleNamespace(id="o1"), SimpleNamespace(id="o2")]

    def get_account(self):
        return SimpleNamespace(account_number="PA123", status=SimpleNamespace(value="ACTIVE"),
                               cash="99000.50", equity="100500.25",
                               trading_blocked=False, account_blocked=False)

    def get_clock(self):
        agora = datetime.now(timezone.utc)
        return SimpleNamespace(is_open=False, next_open=agora, next_close=agora)

    def get_calendar(self, pedido):
        dia = pedido.start
        return [SimpleNamespace(date=dia)] if dia.weekday() < 5 else []

    def get_all_positions(self):
        return [SimpleNamespace(symbol="AAPL", qty="5", avg_entry_price="190.5",
                                current_price="195.0"),
                SimpleNamespace(symbol="TSLA", qty="2", avg_entry_price="400",
                                current_price=None)]

    def get_orders(self, filter=None):
        return [SimpleNamespace(id="abc", side=SimpleNamespace(value="buy"),
                                status=SimpleNamespace(value="accepted"), qty="3")]

    def submit_order(self, pedido):
        self.enviadas.append(pedido)
        return SimpleNamespace(id="ordem-xyz")

    def cancel_order_by_id(self, id_):
        self.canceladas.append(id_)


class DadosFalso:
    def __init__(self, vazio=False):
        self.vazio = vazio

    def get_stock_bars(self, pedido):
        if self.vazio:
            tabela = pd.DataFrame()
        else:
            indice = pd.MultiIndex.from_tuples(
                [("TSLA", pd.Timestamp("2026-10-22", tz="UTC")),
                 ("TSLA", pd.Timestamp("2026-10-23", tz="UTC"))], names=["symbol", "timestamp"])
            tabela = pd.DataFrame({"close": [380.0, 385.5]}, index=indice)
        return SimpleNamespace(df=tabela)


@pytest.fixture
def c():
    obj = object.__new__(Corretora)
    obj.trading, obj.dados = TradingFalso(), DadosFalso()
    return obj


def test_conta(c):
    assert c.conta() == {"numero": "PA123", "status": "ACTIVE", "caixa": 99000.5,
                         "patrimonio": 100500.25, "bloqueada": False}


def test_conta_bloqueada():
    obj = object.__new__(Corretora)
    obj.trading = TradingFalso()
    obj.trading.get_account = lambda: SimpleNamespace(
        account_number="PA1", status="ACTIVE", cash="1", equity="1",
        trading_blocked=True, account_blocked=False)
    assert obj.conta()["bloqueada"] is True


def test_posicoes(c):
    p = c.posicoes()
    assert p["AAPL"] == {"qty": 5.0, "preco_medio": 190.5, "preco_atual": 195.0}
    assert p["TSLA"]["preco_atual"] is None


def test_ordens_abertas(c):
    assert c.ordens_abertas("TSLA") == [
        {"id": "abc", "lado": "buy", "status": "accepted", "qty": "3"}]


def test_ultimo_preco(c):
    assert c.ultimo_preco("TSLA") == 385.5


def test_ultimo_preco_sem_dados(c):
    c.dados = DadosFalso(vazio=True)
    assert c.ultimo_preco("TSLA") is None


def test_dia_de_pregao(c):
    assert c.dia_de_pregao("2026-10-23") is True      # sexta
    assert c.dia_de_pregao("2026-10-24") is False     # sabado
    assert date.fromisoformat("2026-10-24").weekday() == 5


def test_comprar_envia_bracket(c):
    assert c.comprar("TSLA", 2, 360.0, 430.0) == "ordem-xyz"
    pedido = c.trading.enviadas[0]
    assert pedido.order_class == OrderClass.BRACKET and pedido.qty == 2


def test_cancelar_ordens(c):
    assert c.cancelar_ordens("TSLA") == 1
    assert c.trading.canceladas == ["abc"]


def test_vender_a_mercado_dia(c):
    assert c.vender("TSLA", 2) == "ordem-xyz"
    pedido = c.trading.enviadas[0]
    assert pedido.side == OrderSide.SELL and pedido.time_in_force == TimeInForce.DAY


def test_sem_chaves_nao_cria_o_cliente(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    with pytest.raises(ValueError):
        Corretora()


def test_cliente_e_sempre_paper(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "PKteste")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "segredoteste")
    visto = {}

    class TC:
        def __init__(self, chave, segredo, paper=None):
            visto["paper"] = paper

    monkeypatch.setattr(modulo, "TradingClient", TC)
    monkeypatch.setattr(modulo, "StockHistoricalDataClient", lambda *a, **k: object())
    Corretora()
    assert visto["paper"] is True


# ------------------------------------------------- leituras com nova tentativa
def test_leitura_tenta_de_novo_em_queda_de_conexao(c, monkeypatch):
    monkeypatch.setattr(modulo.time, "sleep", lambda s: None)
    original, falhas = c.trading.get_account, [ConnectionError(
        "('Connection aborted.', RemoteDisconnected('Remote end closed connection'))")]

    def instavel():
        if falhas:
            raise falhas.pop()
        return original()

    c.trading.get_account = instavel
    assert c.conta()["numero"] == "PA123"


def test_leitura_desiste_depois_de_3_tentativas(c, monkeypatch):
    monkeypatch.setattr(modulo.time, "sleep", lambda s: None)
    chamadas = []

    def sempre_cai():
        chamadas.append(1)
        raise ConnectionError("Connection aborted")

    c.trading.get_all_positions = sempre_cai
    with pytest.raises(ConnectionError):
        c.posicoes()
    assert len(chamadas) == 3


def test_erro_que_nao_e_de_rede_nao_repete(c, monkeypatch):
    monkeypatch.setattr(modulo.time, "sleep", lambda s: None)
    chamadas = []

    def recusa():
        chamadas.append(1)
        raise RuntimeError('{"message": "unauthorized."}')

    c.trading.get_account = recusa
    with pytest.raises(RuntimeError):
        c.conta()
    assert len(chamadas) == 1


def test_envio_de_ordem_nunca_e_repetido(c, monkeypatch):
    monkeypatch.setattr(modulo.time, "sleep", lambda s: None)
    chamadas = []

    def cai(pedido):
        chamadas.append(pedido)
        raise ConnectionError("Connection aborted")

    c.trading.submit_order = cai
    with pytest.raises(ConnectionError):
        c.comprar("TSLA", 2, 360.0, 430.0)
    with pytest.raises(ConnectionError):
        c.vender("TSLA", 2)
    assert len(chamadas) == 2


def test_pregao_anterior(c):
    assert c.dia_de_pregao("2026-10-26")
    c.trading.get_calendar = lambda pedido: [
        SimpleNamespace(date=date(2026, 10, 22)), SimpleNamespace(date=date(2026, 10, 23))]
    assert c.pregao_anterior("2026-10-26") == "2026-10-23"
    c.trading.get_calendar = lambda pedido: []
    assert c.pregao_anterior("2026-10-26") is None


def test_preco_recente(c):
    momento = datetime(2026, 10, 26, 13, 5, tzinfo=timezone.utc)
    c.dados.get_stock_latest_trade = lambda pedido: {
        "TSLA": SimpleNamespace(price=391.25, timestamp=momento)}
    assert c.preco_recente("TSLA") == (391.25, momento)


# ---------------------------------------------------- Fase 3: data da ultima compra
def test_data_ultima_compra_no_fuso_de_nova_york(c):
    pedidos = []

    def ordens(filter=None):
        pedidos.append(filter)
        return [SimpleNamespace(filled_at=None),                       # cancelada: pula
                # 23/10 01:30 UTC = 22/10 21:30 em Nova York -> dia 22
                SimpleNamespace(filled_at=datetime(2026, 10, 23, 1, 30, tzinfo=timezone.utc)),
                SimpleNamespace(filled_at=datetime(2026, 10, 1, 14, 0, tzinfo=timezone.utc))]
    c.trading.get_orders = ordens
    assert c.data_ultima_compra("NVDA") == "2026-10-22"
    f = pedidos[0]
    assert f.symbols == ["NVDA"] and f.side == OrderSide.BUY and f.status.value == "closed"
    assert f.direction.value == "desc"


def test_data_ultima_compra_sem_compra_executada(c):
    c.trading.get_orders = lambda filter=None: [SimpleNamespace(filled_at=None)]
    assert c.data_ultima_compra("NVDA") is None
    c.trading.get_orders = lambda filter=None: []
    assert c.data_ultima_compra("NVDA") is None

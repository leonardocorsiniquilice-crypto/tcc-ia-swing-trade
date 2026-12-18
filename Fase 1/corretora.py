"""
FASE 1 - conversa com a Alpaca (conta PAPER = simulacao).

Copia da corretora.py da Fase 3 (que e a da Fase 2 + data_ultima_compra), com as
MESMAS leituras e ordens. A Fase 1 acrescenta so duas LEITURAS:
  barras_diarias : candles diarios das acoes (feed IEX) para a mensagem do modelo;
  pregoes_entre  : quantos pregoes houve entre duas datas (calendario da Alpaca),
                   para contar ha quantos pregoes cada posicao esta aberta.

Usa o SDK moderno `alpaca-py`:  pip install alpaca-py
"""
import os
import time
from datetime import date, datetime, timedelta, timezone

from alpaca.common.enums import Sort
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestTradeRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import (
    GetCalendarRequest,
    GetOrdersRequest,
    MarketOrderRequest,
    StopLossRequest,
    TakeProfitRequest,
)


def montar_pedido_compra(symbol, qty, stop, alvo):
    """
    Monta o pedido de COMPRA a mercado COM stop e alvo ("bracket"). Nao envia nada.

    Os dois niveis sao obrigatorios. Quando um dos dois e atingido a Alpaca vende
    sozinha e cancela o outro. Usamos GTC (valida ate cancelar) porque swing trade
    dura varios dias: com "DAY" a protecao sumiria no fim do dia. Ordens bracket
    exigem quantidade INTEIRA de acoes.
    """
    qty = int(qty)
    if qty < 1:
        raise ValueError("quantidade precisa ser de pelo menos 1 acao")
    if stop is None or alvo is None:
        raise ValueError("stop e alvo sao obrigatorios")
    if not (0 < float(stop) < float(alvo)):
        raise ValueError("o stop precisa ser menor que o alvo")
    return MarketOrderRequest(
        symbol=symbol, qty=qty, side=OrderSide.BUY,
        time_in_force=TimeInForce.GTC, order_class=OrderClass.BRACKET,
        take_profit=TakeProfitRequest(limit_price=round(float(alvo), 2)),
        stop_loss=StopLossRequest(stop_price=round(float(stop), 2)))


try:
    from zoneinfo import ZoneInfo
    _NOVA_YORK = ZoneInfo("America/New_York")
except Exception:  # noqa: BLE001  (Windows sem tzdata: usa o pytz, que vem com o TradingAgents)
    import pytz
    _NOVA_YORK = pytz.timezone("America/New_York")


def _ler_com_tentativas(funcao, tentativas=3, espera=3.0):
    """
    Repete uma LEITURA da Alpaca que falhou por oscilacao de rede (ex.: "Connection
    aborted"). So para leituras: ordens NUNCA sao repetidas (risco de ordem dupla).
    """
    for n in range(1, tentativas + 1):
        try:
            return funcao()
        except Exception as erro:  # noqa: BLE001
            texto = f"{type(erro).__name__} {erro}".lower()
            de_rede = any(m in texto for m in ("connection", "timeout", "timed out",
                                                "remotedisconnected", "temporarily",
                                                "502", "503", "504"))
            if not de_rede or n == tentativas:
                raise
            time.sleep(espera)


def _texto(valor):
    """Enum -> texto ('ACTIVE'); qualquer outra coisa -> str."""
    return str(getattr(valor, "value", valor))


class Corretora:
    def __init__(self):
        chave = os.getenv("ALPACA_API_KEY")
        segredo = os.getenv("ALPACA_SECRET_KEY")
        if not chave or not segredo:
            raise ValueError("ALPACA_API_KEY e ALPACA_SECRET_KEY precisam estar no .env")
        # paper=True == conta de simulacao. NUNCA mude para False.
        self.trading = TradingClient(chave, segredo, paper=True)
        self.dados = StockHistoricalDataClient(chave, segredo)

    # ----------------------------------------------------------- leitura
    def conta(self):
        c = _ler_com_tentativas(self.trading.get_account)
        return {
            "numero": _texto(c.account_number),
            "status": _texto(c.status),
            "caixa": float(c.cash),
            "patrimonio": float(c.equity),
            "bloqueada": bool(c.trading_blocked or c.account_blocked),
        }

    def relogio(self):
        r = _ler_com_tentativas(self.trading.get_clock)
        return {"aberto": bool(r.is_open), "proxima_abertura": r.next_open,
                "proximo_fechamento": r.next_close}

    def dia_de_pregao(self, dia):
        """True se a bolsa dos EUA abre em `dia` ('AAAA-MM-DD'); False em fim de semana/feriado."""
        d = date.fromisoformat(dia)
        calendario = _ler_com_tentativas(
            lambda: self.trading.get_calendar(GetCalendarRequest(start=d, end=d)))
        return any(str(item.date) == dia for item in calendario)

    def pregao_anterior(self, dia):
        """Ultimo dia de pregao ANTES de `dia` ('AAAA-MM-DD'), ou None."""
        d = date.fromisoformat(dia)
        calendario = _ler_com_tentativas(
            lambda: self.trading.get_calendar(GetCalendarRequest(start=d - timedelta(days=10),
                                                                 end=d - timedelta(days=1))))
        dias = sorted(str(item.date) for item in calendario if str(item.date) < dia)
        return dias[-1] if dias else None

    def preco_recente(self, symbol):
        """Ultimo negocio no feed IEX (inclui pre-mercado): (preco, momento) ou (None, None)."""
        pedido = StockLatestTradeRequest(symbol_or_symbols=[symbol], feed=DataFeed.IEX)
        negocio = _ler_com_tentativas(lambda: self.dados.get_stock_latest_trade(pedido))[symbol]
        return float(negocio.price), negocio.timestamp

    def posicoes(self):
        """{simbolo: {"qty", "preco_medio", "preco_atual"}} (so ativos com posicao)."""
        resultado = {}
        for p in _ler_com_tentativas(self.trading.get_all_positions):
            atual = float(p.current_price) if p.current_price is not None else None
            resultado[p.symbol] = {"qty": float(p.qty),
                                   "preco_medio": float(p.avg_entry_price),
                                   "preco_atual": atual}
        return resultado

    def ordens_abertas(self, symbol):
        """Ordens ainda abertas do ativo (inclui compra aguardando abertura do mercado)."""
        pedido = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[symbol])
        return [{"id": str(o.id), "lado": _texto(o.side), "status": _texto(o.status),
                 "qty": str(o.qty)}
                for o in _ler_com_tentativas(lambda: self.trading.get_orders(filter=pedido))]

    def data_ultima_compra(self, symbol):
        """Dia (Nova York, 'AAAA-MM-DD') da ultima COMPRA executada do ativo, ou None."""
        pedido = GetOrdersRequest(status=QueryOrderStatus.CLOSED, symbols=[symbol],
                                  side=OrderSide.BUY, limit=50, direction=Sort.DESC)
        for ordem in _ler_com_tentativas(lambda: self.trading.get_orders(filter=pedido)):
            if getattr(ordem, "filled_at", None):
                return ordem.filled_at.astimezone(_NOVA_YORK).strftime("%Y-%m-%d")
        return None

    def ultimo_preco(self, symbol):
        """Ultimo fechamento diario (feed IEX, o unico do plano gratuito). None se nao houver."""
        pedido = StockBarsRequest(
            symbol_or_symbols=[symbol], timeframe=TimeFrame.Day,
            start=datetime.now(timezone.utc) - timedelta(days=10),
            feed=DataFeed.IEX)
        tabela = _ler_com_tentativas(lambda: self.dados.get_stock_bars(pedido)).df
        if tabela.empty:
            return None
        return float(tabela.loc[symbol]["close"].iloc[-1])

    def barras_diarias(self, symbols, dias_corridos=45):
        """
        Candles diarios (feed IEX) dos ultimos `dias_corridos` dias de calendario, de varias
        acoes numa so consulta. Devolve {simbolo: DataFrame com open/high/low/close/volume}.
        Acao sem dados nao aparece no dicionario.
        """
        pedido = StockBarsRequest(
            symbol_or_symbols=list(symbols), timeframe=TimeFrame.Day,
            start=datetime.now(timezone.utc) - timedelta(days=dias_corridos),
            feed=DataFeed.IEX)
        tabela = _ler_com_tentativas(lambda: self.dados.get_stock_bars(pedido)).df
        if tabela.empty:
            return {}
        return {s: tabela.loc[s] for s in tabela.index.get_level_values(0).unique()}

    def pregoes_entre(self, inicio, fim):
        """Numero de pregoes de `inicio` a `fim` ('AAAA-MM-DD'), contando os dois dias."""
        if not inicio or not fim or inicio > fim:
            return 0
        calendario = _ler_com_tentativas(lambda: self.trading.get_calendar(
            GetCalendarRequest(start=date.fromisoformat(inicio), end=date.fromisoformat(fim))))
        return sum(1 for item in calendario if inicio <= str(item.date) <= fim)

    # ------------------------------------------------------------ ordens
    def comprar(self, symbol, qty, stop, alvo):
        ordem = self.trading.submit_order(montar_pedido_compra(symbol, qty, stop, alvo))
        return ordem.id

    def cancelar_ordens(self, symbol):
        """Cancela as ordens abertas do ativo. Necessario antes de vender: enquanto
        stop/alvo estao ativos as acoes ficam reservadas e a Alpaca recusa outra venda."""
        abertas = self.trading.get_orders(
            filter=GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[symbol]))
        for ordem in abertas:
            self.trading.cancel_order_by_id(ordem.id)
        return len(abertas)

    def vender(self, symbol, qty):
        ordem = self.trading.submit_order(MarketOrderRequest(
            symbol=symbol, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.DAY))
        return ordem.id

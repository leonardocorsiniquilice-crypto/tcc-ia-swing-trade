"""
Cliente de integração com a Alpaca (conta PAPER TRADING).

Usa o SDK oficial moderno `alpaca-py` (não confundir com o pacote antigo
e descontinuado `alpaca-trade-api`).

Responsabilidades desta classe:
  - ler informações da conta (patrimônio, caixa disponível);
  - buscar o histórico de preços recentes de VÁRIOS ativos de uma vez;
  - consultar as posições abertas (quantidade, preço de entrada, resultado);
  - enviar ordens: compra com stop-loss e alvo automáticos (ordem
    "bracket") e venda a mercado;
  - cancelar ordens abertas e listar ordens já executadas (usado pelo
    grafico.py para desenhar os ícones de compra e venda).
"""
import os
from datetime import datetime, timedelta, timezone

import pandas as pd
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import (
    MarketOrderRequest,
    TakeProfitRequest,
    StopLossRequest,
    GetOrdersRequest,
)
from alpaca.trading.enums import OrderSide, TimeInForce, OrderClass, QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed


class AlpacaClient:
    def __init__(self):
        api_key = os.getenv("ALPACA_API_KEY")
        secret_key = os.getenv("ALPACA_SECRET_KEY")
        if not api_key or not secret_key:
            raise ValueError(
                "ALPACA_API_KEY e ALPACA_SECRET_KEY precisam estar definidos "
                "no arquivo .env (veja o .env.example)."
            )

        # paper=True == conta de simulação. NUNCA mude para False nesta fase.
        self.trading_client = TradingClient(api_key, secret_key, paper=True)
        self.data_client = StockHistoricalDataClient(api_key, secret_key)

    # ------------------------------------------------------------------
    # Conta e dados de mercado
    # ------------------------------------------------------------------
    def get_account(self):
        """Retorna informações da conta (patrimônio, caixa, etc.)."""
        return self.trading_client.get_account()

    def get_recent_bars_many(self, symbols: list, lookback_days: int = 30) -> dict:
        """
        Busca candles diários dos últimos `lookback_days` dias corridos para
        vários ativos numa única chamada. Devolve {simbolo: DataFrame}.
        Ativos sem dados simplesmente não aparecem no dicionário.

        Observação: contas gratuitas da Alpaca só têm direito aos dados do
        feed IEX (não o SIP consolidado). Por isso pedimos explicitamente
        feed=DataFeed.IEX - sem isso a chamada pode falhar com erro de
        "subscription does not permit..." para contas sem plano pago.
        """
        request_params = StockBarsRequest(
            symbol_or_symbols=list(symbols),
            timeframe=TimeFrame.Day,
            start=datetime.now(timezone.utc) - timedelta(days=lookback_days),
            feed=DataFeed.IEX,
        )
        df = self.data_client.get_stock_bars(request_params).df
        if df.empty:
            return {}

        # O DataFrame vem com multi-index (simbolo, data); separamos por simbolo.
        result = {}
        for symbol in df.index.get_level_values(0).unique():
            result[symbol] = df.loc[symbol]
        return result

    def get_recent_bars(self, symbol: str, lookback_days: int = 30):
        """Versão de um único ativo (DataFrame vazio se não houver dados)."""
        return self.get_recent_bars_many([symbol], lookback_days).get(
            symbol, pd.DataFrame()
        )

    # ------------------------------------------------------------------
    # Posições
    # ------------------------------------------------------------------
    def get_positions_info(self) -> dict:
        """
        Devolve as posições abertas de TODOS os ativos, como
        {simbolo: {"qty", "avg_entry_price", "current_price", "unrealized_plpc"}}.
        (unrealized_plpc é o resultado não realizado como fração: 0.02 = +2%).
        Ativos sem posição não aparecem no dicionário.
        """
        result = {}
        for p in self.trading_client.get_all_positions():
            result[p.symbol] = {
                "qty": float(p.qty),
                "avg_entry_price": float(p.avg_entry_price),
                "current_price": float(p.current_price),
                "unrealized_plpc": float(p.unrealized_plpc),
            }
        return result

    # ------------------------------------------------------------------
    # Ordens
    # ------------------------------------------------------------------
    def submit_bracket_order(self, symbol: str, qty: float,
                             take_profit: float, stop_loss: float):
        """
        Compra a mercado COM saída automática (ordem "bracket"):
          - take_profit: preço-alvo; se o preço chegar lá, a Alpaca vende
            sozinha com lucro;
          - stop_loss: preço de proteção; se o preço cair até lá, a Alpaca
            vende sozinha para limitar a perda.
        Quando uma das duas saídas executa, a outra é cancelada
        automaticamente. Usamos GTC (válida até ser cancelada) porque swing
        trade dura vários dias - com "DAY" a proteção sumiria no fim do dia.
        Ordens bracket exigem quantidade inteira de ações.
        """
        order_request = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.BUY,
            time_in_force=TimeInForce.GTC,
            order_class=OrderClass.BRACKET,
            take_profit=TakeProfitRequest(limit_price=round(take_profit, 2)),
            stop_loss=StopLossRequest(stop_price=round(stop_loss, 2)),
        )
        return self.trading_client.submit_order(order_request)

    def submit_market_order(self, symbol: str, side: str, qty: float):
        """Envia uma ordem a mercado de compra ou venda."""
        order_side = OrderSide.BUY if side.upper() == "BUY" else OrderSide.SELL
        order_request = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=order_side,
            time_in_force=TimeInForce.DAY,
        )
        return self.trading_client.submit_order(order_request)

    def cancel_open_orders(self, symbol: str) -> int:
        """
        Cancela as ordens abertas do ativo (ex.: stop e alvo de uma posição).
        Necessário antes de vender manualmente: enquanto o stop/alvo estão
        ativos, as ações ficam "reservadas" e a Alpaca recusa outra venda.
        Devolve quantas ordens foram canceladas.
        """
        request = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[symbol])
        open_orders = self.trading_client.get_orders(filter=request)
        for order in open_orders:
            self.trading_client.cancel_order_by_id(order.id)
        return len(open_orders)

    def get_filled_orders(self, symbols: list, limit: int = 500) -> list:
        """Lista as ordens já executadas (compras, vendas, stops e alvos)."""
        request = GetOrdersRequest(
            status=QueryOrderStatus.CLOSED, symbols=list(symbols), limit=limit
        )
        orders = self.trading_client.get_orders(filter=request)
        return [o for o in orders if o.filled_at is not None and o.filled_avg_price]

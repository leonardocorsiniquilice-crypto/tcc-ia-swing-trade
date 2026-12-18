"""corretora.py com a biblioteca real da Alpaca, mas sem rede (as respostas sao falsas)."""
import os
import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

import pandas as pd

from tests.apoio import barras


class TestCorretora(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {"ALPACA_API_KEY": "PKTESTE",
                                                 "ALPACA_SECRET_KEY": "segredo"})
        self._env.start()
        from corretora import Corretora
        self.c = Corretora()

    def tearDown(self):
        self._env.stop()

    def test_sempre_conta_paper(self):
        url = self.c.trading._base_url
        self.assertIn("paper", str(getattr(url, "value", url)).lower())

    def test_pregoes_entre_conta_os_dois_dias(self):
        dias = [SimpleNamespace(date=date(2026, 10, d)) for d in (20, 21, 22, 23, 26, 27)]
        self.c.trading.get_calendar = mock.Mock(return_value=dias)
        self.assertEqual(self.c.pregoes_entre("2026-10-21", "2026-10-27"), 5)
        pedido = self.c.trading.get_calendar.call_args.args[0]
        self.assertEqual((pedido.start, pedido.end), (date(2026, 10, 21), date(2026, 10, 27)))
        self.assertEqual(self.c.pregoes_entre(None, "2026-10-27"), 0)

    def test_barras_diarias_separa_por_acao(self):
        a, b = barras(100.0), barras(200.0)
        tabela = pd.concat({"AAPL": a, "MSFT": b}, names=["symbol", "timestamp"])
        self.c.dados.get_stock_bars = mock.Mock(return_value=SimpleNamespace(df=tabela))
        resultado = self.c.barras_diarias(["AAPL", "MSFT", "TSLA"])
        self.assertEqual(sorted(resultado), ["AAPL", "MSFT"])
        self.assertEqual(float(resultado["MSFT"]["close"].iloc[-1]), 200.0)
        pedido = self.c.dados.get_stock_bars.call_args.args[0]
        self.assertEqual(str(getattr(pedido.feed, "value", pedido.feed)).lower(), "iex")

    def test_compra_e_bracket_gtc_com_stop_e_alvo(self):
        from corretora import montar_pedido_compra
        pedido = montar_pedido_compra("MSFT", 1, 528.5, 558.0)
        self.assertEqual(str(getattr(pedido.order_class, "value", pedido.order_class)), "bracket")
        self.assertEqual(str(getattr(pedido.time_in_force, "value", pedido.time_in_force)), "gtc")
        self.assertEqual(pedido.stop_loss.stop_price, 528.5)
        self.assertEqual(pedido.take_profit.limit_price, 558.0)


if __name__ == "__main__":
    unittest.main()

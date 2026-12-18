"""Pecas falsas para os testes: corretora, modelo e dados (nada usa rede)."""
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest import mock

import pandas as pd

ATIVOS = ("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA")
PRECOS = {"AAPL": 341.91, "MSFT": 539.36, "GOOGL": 349.27, "AMZN": 254.76,
          "NVDA": 217.33, "META": 736.58, "TSLA": 362.43}

# variaveis do .env que os testes controlam (as reais do usuario nao podem interferir)
VARIAVEIS = ("TRADE_SYMBOLS", "POSITION_SIZE_USD", "ARREDONDAMENTO", "MODELO_GEMINI",
             "CONDICAO", "GATILHO_VARIACAO", "ALPACA_CONTA_ESPERADA", "TENTATIVAS",
             "ESPERA_TENTATIVA", "GEMINI_LIMITE_DIARIO", "GEMINI_MODEL",
             "GEMINI_FALLBACK_MODEL", "LLM_PROVIDER", "MAX_POSITIONS", "LOG_PATH",
             "TRADE_SYMBOL", "TRADE_QTY", "CLAUDE_MODEL")


def barras(preco_final, n=25, fim="2026-10-27"):
    """n candles diarios terminando em `preco_final` (indice em UTC, como a Alpaca)."""
    dias = pd.bdate_range(end=fim, periods=n)
    fechamentos = [preco_final * (1 - 0.002 * (n - 1 - i)) for i in range(n)]
    linhas = []
    for c in fechamentos:
        linhas.append({"open": c * 0.995, "high": c * 1.01, "low": c * 0.99, "close": c,
                       "volume": 1_200_000.0})
    indice = pd.DatetimeIndex([d.tz_localize("America/New_York").tz_convert("UTC")
                               for d in dias])
    tabela = pd.DataFrame(linhas, index=indice)
    tabela.iloc[-1, tabela.columns.get_loc("close")] = preco_final
    return tabela


class CorretoraFalsa:
    """Mesmos metodos da corretora.py, sem rede. Guarda as ordens 'enviadas'."""

    def __init__(self, numero="PA1TESTE", caixa=100_000.0, posicoes=None, ordens=None,
                 pregao=True, aberto=False, premercado=None, compras=None, pregoes=3,
                 sem_barras=()):
        self.numero, self.caixa = numero, caixa
        self._posicoes = posicoes or {}
        self._ordens = ordens or {}
        self.pregao, self.aberto = pregao, aberto
        self.premercado = premercado or {}
        self.compras = compras or {}
        self._pregoes = pregoes
        self.sem_barras = set(sem_barras)
        self.enviadas, self.canceladas, self.vendas = [], [], []

    def conta(self):
        return {"numero": self.numero, "status": "ACTIVE", "caixa": self.caixa,
                "patrimonio": self.caixa, "bloqueada": False}

    def relogio(self):
        return {"aberto": self.aberto,
                "proxima_abertura": datetime(2026, 10, 28, 13, 30, tzinfo=timezone.utc),
                "proximo_fechamento": None}

    def dia_de_pregao(self, dia):
        return self.pregao

    def pregao_anterior(self, dia):
        return "2026-10-27"

    def preco_recente(self, s):
        preco = self.premercado.get(s, PRECOS[s])
        if preco is None:
            raise ConnectionError("sem negocio")
        return preco, datetime(2026, 10, 28, 12, 50, tzinfo=timezone.utc)

    def posicoes(self):
        return {s: dict(p) for s, p in self._posicoes.items()}

    def ordens_abertas(self, s):
        return list(self._ordens.get(s, []))

    def data_ultima_compra(self, s):
        return self.compras.get(s)

    def pregoes_entre(self, inicio, fim):
        return self._pregoes

    def ultimo_preco(self, s):
        return PRECOS[s]

    def barras_diarias(self, symbols, dias_corridos=45):
        return {s: barras(PRECOS[s]) for s in symbols if s not in self.sem_barras}

    def comprar(self, s, qty, stop, alvo):
        self.enviadas.append((s, qty, stop, alvo))
        return f"ordem-{s}"

    def cancelar_ordens(self, s):
        self.canceladas.append(s)
        return len(self._ordens.get(s, []))

    def vender(self, s, qty):
        self.vendas.append((s, qty))
        return f"venda-{s}"


def resposta_modelo(decisoes=None, analise="Visao geral de teste."):
    """JSON no formato do prompt. `decisoes` = {simbolo: dict parcial}; o resto vira HOLD."""
    decisoes = decisoes or {}
    lista = []
    for s in ATIVOS:
        d = {"symbol": s, "action": "HOLD", "confidence": 0.5, "stop_loss": None,
             "take_profit": None, "time_horizon": None, "reasoning": f"Justificativa {s}."}
        d.update(decisoes.get(s, {}))
        lista.append(d)
    return json.dumps({"analysis": analise, "decisions": lista}, ensure_ascii=False)


class ModeloFalso:
    """Faz o papel do Gemini: devolve respostas prontas e guarda o que recebeu."""

    def __init__(self, *respostas):
        self.respostas = list(respostas) or [resposta_modelo()]
        self.pedidos = []

    def __call__(self, sistema, mensagem):
        self.pedidos.append((sistema, mensagem))
        r = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        if isinstance(r, Exception):
            raise r
        return r, {"chamadas": 1, "erros": 0, "erros_429": 0, "tokens_entrada": 5000,
                   "tokens_saida": 900, "modelo_versao": "gemini-3.5-flash-lite-teste"}


class CasoComPasta(unittest.TestCase):
    """Cada teste roda numa pasta temporaria e com o .env controlado."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="fase1_teste_"))
        limpo = {k: v for k, v in os.environ.items() if k not in VARIAVEIS}
        limpo.update({"ALPACA_API_KEY": "PKTESTE123456", "ALPACA_SECRET_KEY": "segredo-teste",
                      "GOOGLE_API_KEY": "chave-teste-gemini", "ESPERA_TENTATIVA": "0"})
        self._env = mock.patch.dict(os.environ, limpo, clear=True)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def rodar(self, argv, corretora, modelo, data="2026-10-27", **env):
        import executar_fase1
        os.environ.update({k: str(v) for k, v in env.items()})
        saida = StringIO()
        with redirect_stdout(saida), mock.patch.object(executar_fase1, "_hoje_ny",
                                                       return_value=data):
            codigo = executar_fase1.main(argv, corretora=corretora, chamador=modelo,
                                         pasta=self.pasta)
        self.ultima_saida = saida.getvalue()
        return codigo

    def csv(self, nome):
        import csv
        caminho = self.pasta / nome
        if not caminho.exists():
            return []
        with open(caminho, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def jsons(self):
        return sorted((self.pasta / "resultados").glob("rodada_*.json"))

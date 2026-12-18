"""
FASE 3 - medidor de uso do Gemini (plano gratuito; igual a Fase 2).

  ContadorLLM : conta quantas chamadas ao modelo cada analise fez (e os tokens).
  UsoDiario   : soma as chamadas do dia (o limite diario do Gemini zera a meia-noite
                do horario do Pacifico, EUA), guardando num arquivo pequeno.
  cota_diaria_esgotada : le uma mensagem de erro e diz se foi o limite DO DIA.

Sem rede, sem Alpaca, sem modelo (da para testar offline).
"""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

import pytz
from langchain_core.callbacks import BaseCallbackHandler


class ContadorLLM(BaseCallbackHandler):
    """Entregue ao TradingAgentsGraph (callbacks=[...]); conta as chamadas ao modelo."""

    def __init__(self):
        super().__init__()
        self._trava = threading.Lock()      # os 4 analistas rodam ao mesmo tempo
        self.chamadas = 0
        self.erros = 0
        self.erros_429 = 0
        self.tokens_entrada = 0
        self.tokens_saida = 0

    def on_llm_end(self, response, **kwargs):
        entrada = saida = 0
        for geracoes in getattr(response, "generations", None) or []:
            for geracao in geracoes:
                uso = getattr(getattr(geracao, "message", None), "usage_metadata", None)
                if isinstance(uso, dict):
                    entrada += int(uso.get("input_tokens") or 0)
                    saida += int(uso.get("output_tokens") or 0)
        with self._trava:
            self.chamadas += 1
            self.tokens_entrada += entrada
            self.tokens_saida += saida

    def on_llm_error(self, error, **kwargs):
        texto = str(error)
        with self._trava:
            self.erros += 1
            if "429" in texto or "RESOURCE_EXHAUSTED" in texto.upper():
                self.erros_429 += 1

    def foto(self):
        with self._trava:
            return {"chamadas": self.chamadas, "erros": self.erros,
                    "erros_429": self.erros_429, "tokens_entrada": self.tokens_entrada,
                    "tokens_saida": self.tokens_saida}

    @staticmethod
    def diferenca(depois, antes):
        return {k: depois[k] - antes[k] for k in depois}


def cota_diaria_esgotada(erro):
    """
    True se a mensagem de erro parece ser o limite DIARIO esgotado (nao adianta
    tentar de novo hoje). Limite por minuto NAO conta: esse passa esperando.
    Baseado no texto dos erros 429 do Google (ex.: "...RequestsPerDay..."); como o
    texto exato pode mudar, na duvida devolve False (e o programa tenta de novo).
    """
    texto = str(erro).lower().replace("_", "").replace(" ", "")
    if not any(marca in texto for marca in ("429", "quota", "resourceexhausted")):
        return False
    return any(marca in texto for marca in ("perday", "daily"))


class UsoDiario:
    """Total de chamadas ao Gemini no dia (dia = calendario do horario do Pacifico)."""

    def __init__(self, caminho, limite=500, agora=None):
        self.caminho = Path(caminho)
        self.limite = int(limite)           # 0 = nao controlar
        self._agora = agora or (lambda: datetime.now(pytz.timezone("America/Los_Angeles")))

    def _dia(self):
        return self._agora().strftime("%Y-%m-%d")

    def _ler(self):
        try:
            dados = json.loads(self.caminho.read_text(encoding="utf-8"))
            if dados.get("dia") == self._dia() and isinstance(dados.get("chamadas"), int):
                return dados
        except (OSError, ValueError, AttributeError):
            pass
        return {"dia": self._dia(), "chamadas": 0}

    def chamadas_hoje(self):
        return self._ler()["chamadas"]

    def registrar(self, quantidade):
        dados = self._ler()
        dados["chamadas"] += max(0, int(quantidade))
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_name(self.caminho.name + ".tmp")
        temporario.write_text(json.dumps(dados), encoding="utf-8")
        os.replace(temporario, self.caminho)
        return dados["chamadas"]

    def esgotado(self):
        return self.limite > 0 and self.chamadas_hoje() >= self.limite

    def perto_do_limite(self, fracao=0.8):
        return self.limite > 0 and self.chamadas_hoje() >= self.limite * fracao

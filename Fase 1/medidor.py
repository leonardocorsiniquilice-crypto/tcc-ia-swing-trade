"""
FASE 1 - medidor de uso do Gemini (plano gratuito). Mesmas regras das Fases 2 e 3:

  UsoDiario            : soma as chamadas do dia (o limite diario do Gemini zera a
                         meia-noite do horario do Pacifico, EUA), guardando num arquivo
                         pequeno em cache\\ (o contador e so desta fase).
  cota_diaria_esgotada : le uma mensagem de erro e diz se foi o limite DO DIA.

A Fase 1 nao usa o LangChain, entao nao ha o "ContadorLLM": as chamadas e os tokens
vem da propria resposta do Gemini (agente.py).
Sem rede, sem Alpaca, sem modelo (da para testar offline).
"""
import json
import os
from datetime import datetime
from pathlib import Path

import pytz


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

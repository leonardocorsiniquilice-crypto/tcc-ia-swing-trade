"""verificar_tudo.py com corretora e Gemini falsos."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import verificar_tudo as v
from tests.apoio import CorretoraFalsa


def ctx(gemini=None):
    pasta = Path(tempfile.mkdtemp())
    (pasta / ".env").write_text("# teste", encoding="utf-8")
    return SimpleNamespace(gemini=gemini or (lambda m: ("ok", "gemini-3.5-flash-lite-001")),
                           python=(3, 14, 0), pasta=pasta)


ENV_OK = {"GOOGLE_API_KEY": "chave-teste", "ALPACA_API_KEY": "PKTESTE",
          "ALPACA_SECRET_KEY": "segredo", "ALPACA_CONTA_ESPERADA": "PA1TESTE"}


class TestVerificar(unittest.TestCase):
    def rodar(self, env, corretora=None, gemini=None):
        with mock.patch.dict(os.environ, env, clear=True):
            return v.verificar(ctx(gemini), Corretora=lambda: corretora or CorretoraFalsa(),
                               imprimir=False)

    def nivel(self, rel, titulo):
        return [i[0] for i in rel.itens if i[1] == titulo]

    def test_tudo_certo_sem_falha(self):
        rel = self.rodar(ENV_OK)
        self.assertEqual(rel.contar(v.FALHA), 0, rel.itens)
        self.assertEqual(self.nivel(rel, "MODELO_GEMINI"), [v.OK])
        self.assertEqual(self.nivel(rel, "Prompt basico"), [v.OK])

    def test_alias_latest_e_linhas_antigas_avisam(self):
        rel = self.rodar(dict(ENV_OK, MODELO_GEMINI="gemini-flash-latest",
                              LLM_PROVIDER="gemini", MAX_POSITIONS="3"))
        self.assertEqual(self.nivel(rel, "MODELO_GEMINI"), [v.AVISO])
        self.assertEqual(self.nivel(rel, "Linhas antigas no .env"), [v.AVISO])

    def test_valor_diferente_de_1000_avisa(self):
        rel = self.rodar(dict(ENV_OK, POSITION_SIZE_USD="5000"))
        self.assertEqual(self.nivel(rel, "POSITION_SIZE_USD"), [v.AVISO])

    def test_conta_errada_e_falha(self):
        rel = self.rodar(ENV_OK, corretora=CorretoraFalsa(numero="PAOUTRA"))
        self.assertEqual(self.nivel(rel, "Alpaca - conta esperada"), [v.FALHA])

    def test_posicoes_de_teste_avisam(self):
        c = CorretoraFalsa(posicoes={"AAPL": {"qty": 1.0, "preco_medio": 343.88,
                                              "preco_atual": 341.91}})
        self.assertEqual(self.nivel(self.rodar(ENV_OK, corretora=c), "Alpaca - posicoes"),
                         [v.AVISO])

    def test_gemini_chave_invalida(self):
        def ruim(modelo):
            raise RuntimeError("400 API key not valid")
        rel = self.rodar(ENV_OK, gemini=ruim)
        self.assertEqual(self.nivel(rel, "Gemini"), [v.FALHA])

    def test_sem_chaves(self):
        rel = self.rodar({})
        self.assertEqual(self.nivel(rel, "Chave do Gemini"), [v.FALHA])
        self.assertEqual(self.nivel(rel, "ALPACA_API_KEY"), [v.FALHA])


if __name__ == "__main__":
    unittest.main()

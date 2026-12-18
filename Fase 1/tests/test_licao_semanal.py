"""
Licao da autoavaliacao semanal na Fase 1 (licao_semanal.py + mensagem ao modelo).
unittest, sem rede.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import licao_semanal
from tests.apoio import CasoComPasta, CorretoraFalsa, ModeloFalso, resposta_modelo

ARQ = ("SEMANA: 2026-10-26 a 2026-10-30\nVALIDA_DESDE: 2026-11-02\nIDIOMA: {idioma}\n---\n"
       "- Licao um.\n- Licao dois.\n")


def escrever(pasta, idioma="pt", texto=None):
    destino = Path(pasta) / "memoria" / "licao_semanal.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto if texto is not None else ARQ.format(idioma=idioma),
                       encoding="utf-8")


class TestLeitura(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="licao_"))

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_sem_arquivo(self):
        self.assertIsNone(licao_semanal.carregar(self.pasta, "2026-11-02"))
        self.assertEqual(licao_semanal.bloco(None), "")

    def test_vale_a_partir_da_segunda(self):
        escrever(self.pasta)
        self.assertIsNone(licao_semanal.carregar(self.pasta, "2026-10-30"))
        lic = licao_semanal.carregar(self.pasta, "2026-11-02")
        self.assertEqual(lic["texto"], "- Licao um.\n- Licao dois.")
        self.assertEqual(len(lic["sha"]), 12)
        b = licao_semanal.bloco(lic)
        self.assertTrue(b.startswith("AUTOAVALIAÇÃO SEMANAL DA SUA PRÓPRIA CARTEIRA"))
        self.assertTrue(b.endswith("- Licao dois."))
        self.assertEqual(licao_semanal.bloco(licao_semanal.registro(lic)), b)

    def test_ilegivel_e_ignorado(self):
        escrever(self.pasta, texto="sem separador")
        self.assertIsNone(licao_semanal.carregar(self.pasta, "2026-11-02"))
        escrever(self.pasta, texto="SEMANA: s\nVALIDA_DESDE: 2026-11-02\n---\n" + "x" * 9000)
        self.assertEqual(len(licao_semanal.carregar(self.pasta, "2026-11-02")["texto"]),
                         licao_semanal.LIMITE_CARACTERES)


class TestNaMensagem(CasoComPasta):
    def test_sem_licao_a_mensagem_fica_igual(self):
        modelo = ModeloFalso(resposta_modelo())
        self.assertEqual(self.rodar([], CorretoraFalsa(), modelo, data="2026-11-02"), 0)
        self.assertNotIn("AUTOAVALIAÇÃO SEMANAL", modelo.pedidos[0][1])
        pacote = json.loads(self.jsons()[0].read_text(encoding="utf-8"))
        self.assertIsNone(pacote["licao_semanal"])
        self.assertIn("nenhuma valendo hoje", self.ultima_saida)

    def test_licao_vai_na_mensagem_e_fica_registrada(self):
        escrever(self.pasta)
        modelo = ModeloFalso(resposta_modelo())
        self.assertEqual(self.rodar([], CorretoraFalsa(), modelo, data="2026-11-02"), 0)
        sistema, mensagem = modelo.pedidos[0]
        self.assertIn("AUTOAVALIAÇÃO SEMANAL DA SUA PRÓPRIA CARTEIRA (semana 2026-10-26 a "
                      "2026-10-30)", mensagem)
        self.assertIn("- Licao dois.", mensagem)
        self.assertNotIn("Licao dois", sistema)            # o prompt de sistema nao muda
        self.assertLess(mensagem.index("AUTOAVALIAÇÃO"), mensagem.index("=== AAPL"))
        pacote = json.loads(self.jsons()[0].read_text(encoding="utf-8"))
        self.assertEqual(pacote["licao_semanal"]["semana"], "2026-10-26 a 2026-10-30")
        linha = self.csv("decisions_log_fase1_ensaio.csv")[0]
        self.assertEqual(linha["prompt_version"], "P1-v3")    # versao do prompt nao muda

    def test_licao_da_semana_seguinte_nao_vale_antes(self):
        escrever(self.pasta)
        modelo = ModeloFalso(resposta_modelo())
        self.rodar([], CorretoraFalsa(), modelo, data="2026-10-30")
        self.assertNotIn("AUTOAVALIAÇÃO SEMANAL", modelo.pedidos[0][1])


if __name__ == "__main__":
    unittest.main()

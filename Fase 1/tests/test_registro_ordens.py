"""registro.py (CSV e JSON), ordens.py (regras iguais as Fases 2 e 3) e comum.py."""
import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import comum
import registro
from ordens import planejar_ordem

COLUNAS_FASE2 = [
    "run_id", "timestamp", "symbol", "model", "action", "confidence",
    "ref_price", "stop_loss", "take_profit", "qty_ordered", "reasoning",
    "analysis", "qty_before", "order_status", "order_id",
    "condition", "provider", "mode", "analysis_date", "rating", "trader_action",
    "time_horizon", "risk_reward", "stop_source", "target_source",
    "open_orders_before", "analysis_reused", "llm_calls", "tokens_in", "tokens_out",
    "minutes", "account_number", "tradingagents_version", "audit_file",
    "stage", "morning_check", "check_reason", "night_rating",
]


class TestRegistro(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def test_colunas_comecam_iguais_as_da_fase_2(self):
        self.assertEqual(registro.CAMPOS_LOG[:len(COLUNAS_FASE2)], COLUNAS_FASE2)
        self.assertEqual(registro.CAMPOS_LOG[len(COLUNAS_FASE2):],
                         ["prompt_version", "prompt_sha", "days_held", "premarket_change"])

    def test_csv_antigo_e_guardado_com_outro_nome(self):
        caminho = self.pasta / "log.csv"
        caminho.write_text("run_id,symbol\n1,AAPL\n", encoding="utf-8")
        registro.gravar_log(caminho, {c: "" for c in registro.CAMPOS_LOG})
        self.assertTrue((self.pasta / "log_versao_antiga.csv").exists())
        with open(caminho, newline="", encoding="utf-8-sig") as f:
            self.assertEqual(next(csv.reader(f)), registro.CAMPOS_LOG)

    def pacote(self, data, etapa, ativos=("AAPL", "MSFT"), status="ok"):
        return {"schema": registro.SCHEMA, "status_analise": status, "etapa": etapa,
                "ativos": list(ativos), "data_analise": data,
                "resumo": {"analise": "", "decisoes": {a: None for a in ativos}}}

    def test_busca_da_rodada_do_dia_e_da_noite(self):
        r = self.pasta / "resultados"
        registro.salvar_json(r / "rodada_2026-10-27_1.json", self.pacote("2026-10-27", "noite"))
        registro.salvar_json(r / "rodada_2026-10-28_2.json", self.pacote("2026-10-28", "manha"))
        registro.salvar_json(r / "rodada_2026-10-28_3_erro.json",
                             self.pacote("2026-10-28", "noite", status="erro"))
        cam, _ = registro.buscar_rodada_salva(r, "2026-10-28", ("manha",))
        self.assertEqual(cam.name, "rodada_2026-10-28_2.json")
        self.assertEqual(registro.buscar_rodada_salva(r, "2026-10-28", ("noite",)), (None, None))
        cam, _ = registro.buscar_rodada_noite(r, "2026-10-28", "2026-10-27")
        self.assertEqual(cam.name, "rodada_2026-10-27_1.json")
        # mais nova que o pregao anterior serve (rodada de domingo); mais velha, nao
        cam, _ = registro.buscar_rodada_noite(r, "2026-10-28", "2026-10-26")
        self.assertEqual(cam.name, "rodada_2026-10-27_1.json")
        self.assertEqual(registro.buscar_rodada_noite(r, "2026-10-29", "2026-10-28"),
                         (None, None))
        # nao serve se nao cobrir as acoes pedidas
        self.assertEqual(registro.buscar_rodada_noite(r, "2026-10-28", "2026-10-27",
                                                      ativos=["TSLA"]), (None, None))


DECISAO = {"nota": "buy", "revisar": False, "stop": 528.5, "alvo": 558.0}


class TestOrdens(unittest.TestCase):
    def test_copia_igual_a_das_fases_2_e_3(self):
        # o corpo do ordens.py da Fase 1 e o mesmo das outras fases (so muda o cabecalho)
        texto = Path(__file__).resolve().parents[1].joinpath("ordens.py").read_text(
            encoding="utf-8")
        self.assertIn("VALOR_POSICAO_PADRAO = 1000.0", texto)
        self.assertIn("STOP_MIN, STOP_MAX = 0.5, 0.995", texto)
        self.assertIn("ALVO_MIN, ALVO_MAX = 1.005, 2.0", texto)

    def test_compra_de_1000_para_baixo(self):
        p = planejar_ordem(DECISAO, 0, 0, 539.36)
        self.assertEqual((p["status"], p["qty"], p["classe"]), ("PLANEJADA", 1, "bracket"))
        self.assertEqual(planejar_ordem(dict(DECISAO, stop=210, alvo=230), 0, 0, 217.33)["qty"], 4)

    def test_nao_compra_com_ordem_aberta_ou_posicao(self):
        self.assertEqual(planejar_ordem(DECISAO, 0, 1, 539.36)["status"], "IGNORADA_ORDEM_ABERTA")
        self.assertEqual(planejar_ordem(DECISAO, 2, 0, 539.36)["status"], "IGNORADA_JA_POSICIONADO")

    def test_venda_e_hold(self):
        self.assertEqual(planejar_ordem({"nota": "hold"}, 2, 0, 100)["status"], "HOLD")
        p = planejar_ordem({"nota": "sell"}, 2, 2, 100)
        self.assertEqual((p["status"], p["qty"], p["cancelar_antes"]), ("PLANEJADA", 2, True))
        self.assertEqual(planejar_ordem({"nota": "sell"}, 0, 0, 100)["status"],
                         "IGNORADA_SEM_POSICAO")


class TestComum(unittest.TestCase):
    def test_chave_gemini_aceita_os_dois_nomes(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "abc123456"}, clear=True):
            self.assertEqual(comum.chave_gemini(), "abc123456")
        with mock.patch.dict(os.environ, {"GOOGLE_API_KEY": "cole_sua_chave_aqui"}, clear=True):
            self.assertEqual(comum.chave_gemini(), "")

    def test_linhas_antigas(self):
        with mock.patch.dict(os.environ, {"GEMINI_MODEL": "gemini-flash-latest",
                                          "TRADE_QTY": "1"}, clear=True):
            self.assertEqual(comum.linhas_antigas_no_env(), ["GEMINI_MODEL", "TRADE_QTY"])

    def test_esconde_chaves(self):
        with mock.patch.dict(os.environ, {"ALPACA_SECRET_KEY": "segredo-123456"}, clear=True):
            self.assertEqual(comum.esconder_chaves("erro com segredo-123456"), "erro com ***")


if __name__ == "__main__":
    unittest.main()

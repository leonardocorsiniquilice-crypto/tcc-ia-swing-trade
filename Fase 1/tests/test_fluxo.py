"""O programa inteiro (executar_fase1.main) com corretora e modelo falsos."""
import json
import unittest

from tests.apoio import (
    PRECOS,
    CasoComPasta,
    CorretoraFalsa,
    ModeloFalso,
    resposta_modelo,
)

COMPRA_MSFT = {"MSFT": {"action": "BUY", "confidence": 0.65, "stop_loss": 528.5,
                        "take_profit": 558.0, "time_horizon": "3 pregões"}}


class TestRodadaUnica(CasoComPasta):
    def test_ensaio_compra_1000_dolares_sem_enviar(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.assertEqual(self.rodar([], corretora, modelo), 0)
        self.assertEqual(corretora.enviadas, [])          # ensaio: nada enviado
        self.assertEqual(len(modelo.pedidos), 1)          # UMA chamada para as 7
        linhas = {l["symbol"]: l for l in self.csv("decisions_log_fase1_ensaio.csv")}
        self.assertEqual(len(linhas), 7)
        msft = linhas["MSFT"]
        self.assertEqual(msft["order_status"], "ENSAIO_NAO_ENVIADA")
        self.assertEqual(msft["action"], "BUY")
        self.assertEqual(msft["rating"], "BUY")
        self.assertEqual(msft["time_horizon"], "3 pregões")
        self.assertEqual(msft["condition"], "C1_basico")
        self.assertEqual(msft["model"], "gemini-3.5-flash-lite")
        self.assertEqual(msft["mode"], "ENSAIO")
        self.assertEqual(msft["stop_source"], "fluxo_oficial")
        self.assertEqual(msft["prompt_version"], "P1-v3")
        self.assertEqual(linhas["AAPL"]["order_status"], "HOLD")
        # US$ 1.000 em acoes inteiras, para baixo: 1000 // 539.36 = 1
        planos = json.loads(self.jsons()[0].read_text(encoding="utf-8"))["execucoes"]
        plano = [e for e in planos if e["ativo"] == "MSFT"][0]["plano"]
        self.assertEqual(plano["qty"], int(1000 // PRECOS["MSFT"]))
        # uso do Gemini so na primeira linha da rodada (analise conjunta)
        chamadas = sum(int(l["llm_calls"] or 0) for l in linhas.values())
        self.assertEqual(chamadas, 1)

    def test_segunda_rodada_no_mesmo_dia_reaproveita(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.rodar([], corretora, modelo)
        self.rodar([], corretora, modelo)
        self.assertEqual(len(modelo.pedidos), 1)
        segunda = self.csv("decisions_log_fase1_ensaio.csv")[7:]
        self.assertTrue(all(l["analysis_reused"] == "True" for l in segunda))

    def test_analise_com_mercado_aberto_nao_e_reaproveitada_depois(self):
        modelo = ModeloFalso()
        self.rodar(["--noite"], CorretoraFalsa(aberto=True), modelo)   # rodou antes da hora
        self.assertIn("dados parciais", modelo.pedidos[0][1])
        self.rodar(["--noite"], CorretoraFalsa(aberto=False), modelo)
        self.assertEqual(len(modelo.pedidos), 2)
        self.assertNotIn("dados parciais", modelo.pedidos[1][1])

    def test_refazer_chama_de_novo(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso()
        self.rodar([], corretora, modelo)
        self.rodar(["--refazer"], corretora, modelo)
        self.assertEqual(len(modelo.pedidos), 2)

    def test_enviar_sem_conta_esperada_para(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.assertEqual(self.rodar(["--enviar"], corretora, modelo), 2)
        self.assertEqual(modelo.pedidos, [])
        self.assertEqual(corretora.enviadas, [])

    def test_enviar_com_conta_certa_envia_bracket(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso(resposta_modelo(COMPRA_MSFT))
        codigo = self.rodar(["--enviar"], corretora, modelo, ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(codigo, 0)
        self.assertEqual(corretora.enviadas, [("MSFT", 1, 528.5, 558.0)])
        linha = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(linha["order_status"], "ENVIADA")
        self.assertEqual(linha["order_id"], "ordem-MSFT")

    def test_conta_errada_para_ate_no_ensaio(self):
        corretora, modelo = CorretoraFalsa(numero="PAOUTRA"), ModeloFalso()
        self.assertEqual(self.rodar([], corretora, modelo, ALPACA_CONTA_ESPERADA="PA1TESTE"), 2)
        self.assertEqual(modelo.pedidos, [])

    def test_ordem_pendente_impede_nova_compra(self):
        # corrige o F1-01: compra na fila (antes da abertura) nao e repetida
        corretora = CorretoraFalsa(ordens={"MSFT": [{"id": "1", "lado": "buy",
                                                     "status": "accepted", "qty": "1"}]})
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.rodar(["--enviar"], corretora, modelo, ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(corretora.enviadas, [])
        linha = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(linha["order_status"], "IGNORADA_ORDEM_ABERTA")

    def test_sem_limite_de_posicoes(self):
        compras = {s: {"action": "BUY", "confidence": 0.6, "stop_loss": PRECOS[s] * 0.97,
                       "take_profit": PRECOS[s] * 1.04, "time_horizon": "4 pregões"}
                   for s in ("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA")}
        corretora = CorretoraFalsa()
        self.rodar(["--enviar"], corretora, ModeloFalso(resposta_modelo(compras)),
                   ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(len(corretora.enviadas), 5)    # antes o limite era 3

    def test_caixa_limita_e_compra_mais_confiante_primeiro(self):
        compras = {"AAPL": {"action": "BUY", "confidence": 0.55, "stop_loss": 330,
                            "take_profit": 355}, "NVDA": {"action": "BUY", "confidence": 0.8,
                                                          "stop_loss": 210, "take_profit": 230}}
        corretora = CorretoraFalsa(caixa=1100.0)
        self.rodar(["--enviar"], corretora, ModeloFalso(resposta_modelo(compras)),
                   ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual([e[0] for e in corretora.enviadas], ["NVDA"])
        aapl = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "AAPL"][0]
        self.assertEqual(aapl["order_status"], "IGNORADA_SEM_CAIXA")

    def test_venda_vem_antes_e_cancela_stop_alvo(self):
        corretora = CorretoraFalsa(
            posicoes={"TSLA": {"qty": 2.0, "preco_medio": 380.0, "preco_atual": 362.43}},
            ordens={"TSLA": [{"id": "s", "lado": "sell", "status": "held", "qty": "2"}]},
            compras={"TSLA": "2026-10-20"}, pregoes=6)
        modelo = ModeloFalso(resposta_modelo({"TSLA": {"action": "SELL", "confidence": 0.7},
                                               **COMPRA_MSFT}))
        self.rodar(["--enviar"], corretora, modelo, ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(corretora.vendas, [("TSLA", 2.0)])
        self.assertEqual(corretora.canceladas, ["TSLA"])
        simbolos = [l["symbol"] for l in self.csv("decisions_log_fase1.csv")]
        self.assertEqual(simbolos[0], "TSLA")          # vendas primeiro
        tsla = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "TSLA"][0]
        self.assertEqual(tsla["days_held"], "6")
        mensagem = modelo.pedidos[0][1]
        self.assertIn("aberta há 6 pregão(ões)", mensagem)
        self.assertIn("completou o prazo de 5 pregões", mensagem)

    def test_niveis_invalidos_nao_compram(self):
        ruim = {"MSFT": {"action": "BUY", "confidence": 0.9, "stop_loss": 545.0,
                         "take_profit": 558.0}}
        corretora = CorretoraFalsa()
        self.rodar(["--enviar"], corretora, ModeloFalso(resposta_modelo(ruim)),
                   ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(corretora.enviadas, [])
        msft = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["order_status"], "IGNORADA_NIVEIS_INVALIDOS")

    def test_compra_sem_alvo_nao_compra(self):
        sem_alvo = {"MSFT": {"action": "BUY", "confidence": 0.9, "stop_loss": 528.0}}
        corretora = CorretoraFalsa()
        self.rodar(["--enviar"], corretora, ModeloFalso(resposta_modelo(sem_alvo)),
                   ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(corretora.enviadas, [])
        msft = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["order_status"], "IGNORADA_NIVEIS_AUSENTES")

    def test_falha_do_modelo_nao_opera(self):
        corretora = CorretoraFalsa()
        modelo = ModeloFalso(RuntimeError("503 UNAVAILABLE"))
        codigo = self.rodar(["--enviar"], corretora, modelo, ALPACA_CONTA_ESPERADA="PA1TESTE",
                            TENTATIVAS=2)
        self.assertEqual(codigo, 1)
        self.assertEqual(len(modelo.pedidos), 2)       # TENTATIVAS=2
        self.assertEqual(corretora.enviadas, [])
        linhas = self.csv("decisions_log_fase1.csv")
        self.assertEqual(len(linhas), 7)
        self.assertTrue(all(l["order_status"].startswith("SEM_DECISAO_VALIDA") for l in linhas))
        self.assertTrue(list((self.pasta / "resultados").glob("*_erro.json")))

    def test_resposta_ilegivel_nao_opera(self):
        corretora = CorretoraFalsa()
        codigo = self.rodar(["--enviar"], corretora, ModeloFalso("isto nao e json"),
                            ALPACA_CONTA_ESPERADA="PA1TESTE", TENTATIVAS=1)
        self.assertEqual(codigo, 1)
        self.assertEqual(corretora.enviadas, [])

    def test_acao_esquecida_pelo_modelo_nao_opera(self):
        texto = json.dumps({"analysis": "x", "decisions": [
            {"symbol": "MSFT", "action": "BUY", "confidence": 0.7, "stop_loss": 528,
             "take_profit": 558}]})
        corretora = CorretoraFalsa()
        self.rodar(["--enviar"], corretora, ModeloFalso(texto), ALPACA_CONTA_ESPERADA="PA1TESTE")
        linhas = {l["symbol"]: l for l in self.csv("decisions_log_fase1.csv")}
        self.assertEqual(linhas["AAPL"]["order_status"], "SEM_DECISAO_VALIDA: resposta_invalida")
        self.assertEqual(linhas["MSFT"]["order_status"], "ENVIADA")

    def test_cota_diaria_local_esgotada_nao_chama(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso()
        (self.pasta / "cache").mkdir()
        import pytz
        from datetime import datetime
        dia = datetime.now(pytz.timezone("America/Los_Angeles")).strftime("%Y-%m-%d")
        (self.pasta / "cache" / "uso_gemini_diario.json").write_text(
            json.dumps({"dia": dia, "chamadas": 500}), encoding="utf-8")
        self.assertEqual(self.rodar([], corretora, modelo), 1)
        self.assertEqual(modelo.pedidos, [])
        linhas = self.csv("decisions_log_fase1_ensaio.csv")
        self.assertTrue(all(l["order_status"] == "SEM_DECISAO_VALIDA: COTA_DO_DIA"
                            for l in linhas))

    def test_acao_sem_candles_fica_fora(self):
        corretora = CorretoraFalsa(sem_barras={"META"})
        modelo = ModeloFalso()
        self.rodar([], corretora, modelo)
        self.assertNotIn("=== META", modelo.pedidos[0][1])
        meta = [l for l in self.csv("decisions_log_fase1_ensaio.csv") if l["symbol"] == "META"][0]
        self.assertEqual(meta["order_status"], "SEM_DECISAO_VALIDA: SEM_DADOS_DE_PRECO")

    def test_opcao_desconhecida(self):
        self.assertEqual(self.rodar(["--envia"], CorretoraFalsa(), ModeloFalso()), 2)

    def test_noite_com_enviar_e_recusado(self):
        self.assertEqual(self.rodar(["--noite", "--enviar"], CorretoraFalsa(), ModeloFalso()), 2)

    def test_linhas_antigas_do_env_sao_avisadas_e_ignoradas(self):
        corretora, modelo = CorretoraFalsa(), ModeloFalso()
        self.rodar([], corretora, modelo, GEMINI_MODEL="gemini-flash-latest", MAX_POSITIONS="3")
        self.assertIn("linhas da versao antiga", self.ultima_saida)
        linha = self.csv("decisions_log_fase1_ensaio.csv")[0]
        self.assertEqual(linha["model"], "gemini-3.5-flash-lite")


class TestNoiteEManha(CasoComPasta):
    def noite(self, modelo, corretora=None):
        corretora = corretora or CorretoraFalsa()
        codigo = self.rodar(["--noite"], corretora, modelo, data="2026-10-27")
        self.assertEqual(codigo, 0)
        return corretora

    def test_noite_planeja_e_nao_envia(self):
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        corretora = self.noite(modelo)
        self.assertEqual(corretora.enviadas, [])
        msft = [l for l in self.csv("decisions_log_fase1_noite.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["order_status"], "NOITE_PLANEJADA")
        self.assertEqual(msft["stage"], "NOITE")
        pacote = json.loads(self.jsons()[0].read_text(encoding="utf-8"))
        self.assertEqual(pacote["precos_ref"]["MSFT"], PRECOS["MSFT"])

    def test_noite_sem_pregao_nao_gasta_gemini(self):
        modelo = ModeloFalso()
        codigo = self.rodar(["--noite"], CorretoraFalsa(pregao=False), modelo)
        self.assertEqual(codigo, 0)
        self.assertEqual(modelo.pedidos, [])

    def test_manha_sem_variacao_usa_a_noite_sem_chamar(self):
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.noite(modelo)
        corretora = CorretoraFalsa(premercado={"MSFT": PRECOS["MSFT"] * 1.01})
        codigo = self.rodar(["--manha", "--enviar"], corretora, modelo, data="2026-10-28",
                            ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(codigo, 0)
        self.assertEqual(len(modelo.pedidos), 1)       # so a da noite
        self.assertEqual(corretora.enviadas, [("MSFT", 1, 528.5, 558.0)])
        msft = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["morning_check"], "sem_fato_relevante")
        self.assertEqual(msft["night_rating"], "BUY")
        self.assertEqual(msft["stage"], "MANHA")
        self.assertEqual(msft["premarket_change"], "1.0")
        self.assertEqual(msft["analysis_reused"], "True")

    def test_manha_com_variacao_grande_reanalisa_so_aquela_acao(self):
        noite = resposta_modelo({**COMPRA_MSFT, "NVDA": {"action": "BUY", "confidence": 0.6,
                                                         "stop_loss": 210, "take_profit": 230}})
        manha = resposta_modelo({"NVDA": {"action": "HOLD", "confidence": 0.7},
                                 "MSFT": {"action": "HOLD", "confidence": 0.9}})
        modelo = ModeloFalso(noite, manha)
        self.noite(modelo)
        corretora = CorretoraFalsa(premercado={"NVDA": PRECOS["NVDA"] * 0.95})   # -5%
        self.rodar(["--manha", "--enviar"], corretora, modelo, data="2026-10-28",
                   ALPACA_CONTA_ESPERADA="PA1TESTE")
        self.assertEqual(len(modelo.pedidos), 2)       # noite + 1 reanalise
        self.assertIn("Último negócio fora do pregão (IEX): US$", modelo.pedidos[1][1])
        self.assertIn("(28/10 08:50 de Nova York)", modelo.pedidos[1][1])
        self.assertIn("variação de -5.00%", modelo.pedidos[1][1])
        # NVDA: vale a manha (HOLD); MSFT: vale a noite (BUY), mesmo a manha dizendo HOLD
        self.assertEqual(corretora.enviadas, [("MSFT", 1, 528.5, 558.0)])
        linhas = {l["symbol"]: l for l in self.csv("decisions_log_fase1.csv")}
        self.assertEqual(linhas["NVDA"]["morning_check"], "fato_relevante")
        self.assertEqual(linhas["NVDA"]["rating"], "HOLD")
        self.assertEqual(linhas["NVDA"]["night_rating"], "BUY")
        self.assertEqual(linhas["MSFT"]["morning_check"], "sem_fato_relevante")
        # rodar a manha de novo nao gasta Gemini
        self.rodar(["--manha"], CorretoraFalsa(premercado={"NVDA": PRECOS["NVDA"] * 0.95}),
                   modelo, data="2026-10-28")
        self.assertEqual(len(modelo.pedidos), 2)

    def test_manha_sem_preco_do_premercado_mantem_a_noite(self):
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.noite(modelo)
        corretora = CorretoraFalsa(premercado={"MSFT": None})
        self.rodar(["--manha"], corretora, modelo, data="2026-10-28")
        self.assertEqual(len(modelo.pedidos), 1)
        msft = [l for l in self.csv("decisions_log_fase1_ensaio.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["morning_check"], "checagem_falhou")
        self.assertEqual(msft["order_status"], "ENSAIO_NAO_ENVIADA")

    def test_manha_sem_analise_da_noite_analisa_agora(self):
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        self.rodar(["--manha"], CorretoraFalsa(), modelo, data="2026-10-28")
        self.assertEqual(len(modelo.pedidos), 1)
        self.assertIn("Último negócio fora do pregão", modelo.pedidos[0][1])
        msft = [l for l in self.csv("decisions_log_fase1_ensaio.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["morning_check"], "sem_analise_noite")

    def test_reanalise_que_falha_nao_opera_a_acao_com_variacao(self):
        modelo = ModeloFalso(resposta_modelo({"NVDA": {"action": "BUY", "confidence": 0.6,
                                                       "stop_loss": 210, "take_profit": 230}}),
                             RuntimeError("500 INTERNAL"))
        self.noite(modelo)
        corretora = CorretoraFalsa(premercado={"NVDA": PRECOS["NVDA"] * 1.06})
        self.rodar(["--manha", "--enviar"], corretora, modelo, data="2026-10-28",
                   ALPACA_CONTA_ESPERADA="PA1TESTE", TENTATIVAS=1)
        self.assertEqual(corretora.enviadas, [])
        nvda = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "NVDA"][0]
        self.assertEqual(nvda["order_status"], "SEM_DECISAO_VALIDA: reanalise_falhou")


if __name__ == "__main__":
    unittest.main()


class TestRodadaDeDomingo(CasoComPasta):
    """Rodada de domingo (01/11/2026): a noite roda com --domingo e serve a manha de segunda."""

    def escrever_licao(self):
        destino = self.pasta / "memoria" / "licao_semanal.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text("SEMANA: 2026-10-26 a 2026-10-30\nVALIDA_DESDE: 2026-11-02\n"
                           "IDIOMA: pt\n---\n- Licao um.\n", encoding="utf-8")

    def test_domingo_sem_a_opcao_continua_pulado(self):
        modelo = ModeloFalso()
        self.assertEqual(self.rodar(["--noite"], CorretoraFalsa(pregao=False), modelo,
                                    data="2026-11-01"), 0)
        self.assertEqual(modelo.pedidos, [])

    def test_opcao_num_sabado_continua_pulado(self):
        modelo = ModeloFalso()
        self.assertEqual(self.rodar(["--noite", "--domingo"], CorretoraFalsa(pregao=False),
                                    modelo, data="2026-10-31"), 0)
        self.assertEqual(modelo.pedidos, [])

    def test_domingo_analisa_com_a_licao_e_a_segunda_reaproveita(self):
        self.escrever_licao()
        modelo = ModeloFalso(resposta_modelo(COMPRA_MSFT))
        corretora = CorretoraFalsa(pregao=False)
        self.assertEqual(self.rodar(["--noite", "--domingo"], corretora, modelo,
                                    data="2026-11-01"), 0)
        self.assertIn("RODADA DE DOMINGO", self.ultima_saida)
        self.assertEqual(len(modelo.pedidos), 1)
        self.assertIn("AUTOAVALIAÇÃO SEMANAL", modelo.pedidos[0][1])   # licao ja vale
        self.assertEqual(corretora.enviadas, [])
        # manha de segunda: usa a analise de domingo (pregao anterior: 27/10 na corretora falsa)
        manha = CorretoraFalsa()
        self.assertEqual(self.rodar(["--manha", "--enviar"], manha, modelo, data="2026-11-02",
                                    ALPACA_CONTA_ESPERADA="PA1TESTE"), 0)
        self.assertEqual(len(modelo.pedidos), 1)                       # nenhuma chamada nova
        self.assertEqual(manha.enviadas, [("MSFT", 1, 528.5, 558.0)])
        msft = [l for l in self.csv("decisions_log_fase1.csv") if l["symbol"] == "MSFT"][0]
        self.assertEqual(msft["morning_check"], "sem_fato_relevante")
        self.assertEqual(msft["night_rating"], "BUY")
        self.assertEqual(msft["analysis_reused"], "True")

    def test_noite_de_dia_util_nao_antecipa_a_licao(self):
        self.escrever_licao()
        modelo = ModeloFalso()
        self.rodar(["--noite", "--domingo"], CorretoraFalsa(), modelo, data="2026-10-30")
        self.assertNotIn("RODADA DE DOMINGO", self.ultima_saida)
        self.assertNotIn("AUTOAVALIAÇÃO SEMANAL", modelo.pedidos[0][1])

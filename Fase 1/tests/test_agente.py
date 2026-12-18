"""agente.py: prompt, mensagem, leitura da resposta e a chamada ao Gemini (simulada)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agente
from tests.apoio import PRECOS, barras, resposta_modelo


def dados_7(posicoes=None, pregoes=None, premercado=None):
    posicoes, pregoes, premercado = posicoes or {}, pregoes or {}, premercado or {}
    return {s: {"barras": barras(p), "posicao": posicoes.get(s), "pregoes": pregoes.get(s),
                "premercado": premercado.get(s)} for s, p in PRECOS.items()}


CONTEXTO = {"data": "2026-10-27", "etapa": "noite", "caixa": 98_765.4, "valor_compra": 1000.0,
            "mercado_aberto": False}


class TestPrompt(unittest.TestCase):
    def test_prompt_real_tem_versao_e_as_regras_novas(self):
        p = agente.carregar_prompt()
        self.assertEqual(p["versao"], "P1-v3")
        self.assertIn("Não há notícias nem dados fundamentalistas.", p["texto"])  # mantida
        self.assertIn("Use o seu próprio critério e o método de análise que preferir.",
                      p["texto"])
        self.assertNotIn("Seja conservador", p["texto"])                           # P1-v3
        self.assertNotIn("Na dúvida, responda HOLD", p["texto"])
        self.assertIn("É permitido responder HOLD para todas as ações.", p["texto"])
        self.assertNotIn("VERSAO", p["texto"])                     # nao vai ao modelo
        self.assertIn("de 2 a 5 pregões", p["texto"])
        self.assertIn('"time_horizon"', p["texto"])
        self.assertIn("Não há limite de posições abertas", p["texto"])
        self.assertNotIn("Se houver mais boas oportunidades do que vagas", p["texto"])
        self.assertEqual(len(p["sha"]), 12)

    def test_sha_muda_quando_o_texto_muda(self):
        pasta = Path(tempfile.mkdtemp())
        a, b = pasta / "a.txt", pasta / "b.txt"
        a.write_text("VERSAO: X\nTexto um.", encoding="utf-8")
        b.write_text("VERSAO: X\nTexto dois.", encoding="utf-8")
        self.assertNotEqual(agente.carregar_prompt(a)["sha"], agente.carregar_prompt(b)["sha"])

    def test_prompt_ausente(self):
        with self.assertRaises(FileNotFoundError):
            agente.carregar_prompt(Path(tempfile.mkdtemp()) / "nao_existe.txt")


class TestMensagem(unittest.TestCase):
    def test_mensagem_basica(self):
        m = agente.montar_mensagem(dados_7(), CONTEXTO)
        self.assertIn("as 7 Magníficas", m)
        self.assertIn("caixa disponível US$ 98,765.40", m)
        self.assertIn("Cada nova compra usa cerca de US$ 1,000", m)
        self.assertNotIn("Limite de posições", m)
        self.assertNotIn("dados parciais", m)                      # mercado fechado
        self.assertNotIn("fora do pregão", m)
        self.assertEqual(m.count("Histórico diário (últimos 20 pregões"), 7)
        self.assertTrue(m.endswith("Analise as 7 ações em conjunto e informe sua decisão "
                                   "para cada uma."))

    def test_posicao_com_pregoes_e_aviso_de_prazo(self):
        pos = {"AAPL": {"qty": 1.0, "preco_medio": 343.88, "preco_atual": 341.91},
               "NVDA": {"qty": 4.0, "preco_medio": 210.0, "preco_atual": 217.33}}
        m = agente.montar_mensagem(dados_7(pos, {"AAPL": 5, "NVDA": 2}), CONTEXTO)
        self.assertIn("1 ação, preço médio de entrada US$ 343.88, resultado atual -0.57%, "
                      "aberta há 5 pregão(ões)", m)
        self.assertIn("completou o prazo de 5 pregões", m)
        bloco_nvda = m.split("=== NVDA (Nvidia) ===")[1].split("\n=== ")[0]
        self.assertIn("aberta há 2 pregão(ões)", bloco_nvda)
        self.assertNotIn("completou o prazo", bloco_nvda)

    def test_mercado_aberto_avisa_dado_parcial(self):
        m = agente.montar_mensagem(dados_7(), dict(CONTEXTO, mercado_aberto=True))
        self.assertIn("dados parciais", m)

    def test_manha_mostra_premercado(self):
        pm = {"TSLA": {"preco": 345.0, "hora": "27/10 16:58", "variacao": -4.81}}
        m = agente.montar_mensagem(dados_7(premercado=pm), dict(CONTEXTO, etapa="manha"))
        self.assertIn("antes da abertura", m)
        self.assertIn("Último negócio fora do pregão (IEX): US$ 345.00 (27/10 16:58 de Nova "
                      "York), variação de -4.81% desde o fechamento", m)
        self.assertIn("pós-mercado do dia anterior ou pré-mercado de hoje", m)


class TestResposta(unittest.TestCase):
    def test_leitura_normal_com_prazo(self):
        r = agente.ler_resposta(resposta_modelo({"MSFT": {
            "action": "buy", "confidence": 1.7, "stop_loss": "528.5", "take_profit": 558,
            "time_horizon": "3 pregões"}}), list(PRECOS))
        d = r["decisoes"]["MSFT"]
        self.assertEqual((d["acao"], d["confianca"], d["stop"], d["alvo"], d["prazo"]),
                         ("BUY", 1.0, 528.5, 558.0, "3 pregões"))
        self.assertIsNone(r["decisoes"]["AAPL"]["prazo"])

    def test_cerca_de_codigo_e_texto_extra(self):
        bruto = "Aqui esta:\n```json\n" + resposta_modelo() + "\n```"
        self.assertEqual(len(agente.ler_resposta(bruto, list(PRECOS))["decisoes"]), 7)

    def test_acao_invalida_vira_none(self):
        texto = json.dumps({"analysis": "", "decisions": [
            {"symbol": "AAPL", "action": "COMPRAR", "confidence": 0.5},
            {"symbol": "MSFT", "action": "HOLD"}]})
        r = agente.ler_resposta(texto, ["AAPL", "MSFT", "TSLA"])
        self.assertIsNone(r["decisoes"]["AAPL"])
        self.assertEqual(r["decisoes"]["MSFT"]["acao"], "HOLD")
        self.assertIsNone(r["decisoes"]["TSLA"])                    # esquecida

    def test_preco_negativo_vira_none(self):
        r = agente.ler_resposta(resposta_modelo({"MSFT": {"action": "BUY", "stop_loss": -1,
                                                           "take_profit": "abc"}}), list(PRECOS))
        self.assertIsNone(r["decisoes"]["MSFT"]["stop"])
        self.assertIsNone(r["decisoes"]["MSFT"]["alvo"])

    def test_json_invalido(self):
        with self.assertRaises(ValueError):
            agente.ler_resposta("nada de json aqui", list(PRECOS))

    def test_sem_lista_decisions(self):
        with self.assertRaises(ValueError):
            agente.ler_resposta('{"analysis": "x"}', list(PRECOS))


# ------------------------------------------------------------- Gemini simulado
class RespostaFalsa:
    def __init__(self, texto):
        self.text = texto
        self.model_version = "gemini-3.5-flash-lite-001"
        self.usage_metadata = mock.Mock(prompt_token_count=5200, candidates_token_count=800,
                                        thoughts_token_count=300)


class ClienteFalso:
    criados = []

    def __init__(self, api_key=None, http_options=None):
        self.api_key, self.http_options = api_key, http_options
        self.models = mock.Mock()
        ClienteFalso.criados.append(self)


class TestChamadorGemini(unittest.TestCase):
    def setUp(self):
        from google.genai import errors
        self.errors = errors
        ClienteFalso.criados = []
        self._p = mock.patch("google.genai.Client", ClienteFalso)
        self._p.start()

    def tearDown(self):
        self._p.stop()

    def chamador(self, *efeitos):
        dormidas = []
        chamar = agente.criar_chamador_gemini("chave-teste", "gemini-3.5-flash-lite",
                                              dormir=dormidas.append, aviso=lambda *a: None)
        cliente = ClienteFalso.criados[-1]
        cliente.models.generate_content.side_effect = list(efeitos)
        return chamar, cliente, dormidas

    def test_parametros_iguais_aos_das_fases_2_e_3(self):
        chamar, cliente, _ = self.chamador(RespostaFalsa("{}"))
        texto, uso = chamar("SISTEMA", "MENSAGEM")
        kwargs = cliente.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], "gemini-3.5-flash-lite")
        self.assertEqual(kwargs["contents"], "MENSAGEM")
        config = kwargs["config"]
        self.assertEqual(config.system_instruction, "SISTEMA")
        self.assertEqual(config.response_mime_type, "application/json")
        self.assertIsNone(config.temperature)           # padrao do Gemini, como nas Fases 2/3
        self.assertIsNone(config.thinking_config)       # idem
        self.assertEqual(cliente.http_options.timeout, 600_000)
        self.assertEqual(cliente.api_key, "chave-teste")
        self.assertEqual(uso["chamadas"], 1)
        self.assertEqual(uso["tokens_entrada"], 5200)
        self.assertEqual(uso["tokens_saida"], 1100)     # texto + pensamento
        self.assertEqual(uso["modelo_versao"], "gemini-3.5-flash-lite-001")

    def test_erro_passageiro_tenta_de_novo(self):
        e503 = self.errors.ServerError(503, {"error": {"code": 503, "message": "overloaded",
                                                       "status": "UNAVAILABLE"}})
        chamar, cliente, dormidas = self.chamador(e503, e503, RespostaFalsa("{}"))
        texto, uso = chamar("S", "M")
        self.assertEqual(texto, "{}")
        self.assertEqual(dormidas, [4, 8])
        self.assertEqual(uso["erros"], 2)

    def test_limite_por_minuto_tenta_de_novo(self):
        e429 = self.errors.ClientError(429, {"error": {
            "code": 429, "status": "RESOURCE_EXHAUSTED",
            "message": "Quota exceeded", "details": [{"violations": [
                {"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}]}})
        chamar, cliente, dormidas = self.chamador(e429, RespostaFalsa("{}"))
        _, uso = chamar("S", "M")
        self.assertEqual(uso["erros_429"], 1)
        self.assertEqual(dormidas, [4])

    def test_limite_do_dia_para_na_hora(self):
        e429 = self.errors.ClientError(429, {"error": {
            "code": 429, "status": "RESOURCE_EXHAUSTED",
            "message": "Quota exceeded for metric: generate_content_free_tier_requests, "
                       "limit: 500", "details": [{"violations": [
                           {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}})
        chamar, cliente, dormidas = self.chamador(e429, RespostaFalsa("{}"))
        with self.assertRaises(agente.CotaDiariaEsgotada):
            chamar("S", "M")
        self.assertEqual(dormidas, [])

    def test_erro_definitivo_nao_repete(self):
        e400 = self.errors.ClientError(400, {"error": {"code": 400, "message": "bad model",
                                                       "status": "INVALID_ARGUMENT"}})
        chamar, cliente, dormidas = self.chamador(e400)
        with self.assertRaises(self.errors.ClientError):
            chamar("S", "M")
        self.assertEqual(cliente.models.generate_content.call_count, 1)

    def test_desiste_depois_de_6_novas_tentativas(self):
        e500 = self.errors.ServerError(500, {"error": {"code": 500, "message": "x",
                                                       "status": "INTERNAL"}})
        chamar, cliente, dormidas = self.chamador(*([e500] * 7))
        with self.assertRaises(self.errors.ServerError):
            chamar("S", "M")
        self.assertEqual(cliente.models.generate_content.call_count, 7)
        self.assertEqual(dormidas, list(agente.ESPERAS))


if __name__ == "__main__":
    unittest.main()

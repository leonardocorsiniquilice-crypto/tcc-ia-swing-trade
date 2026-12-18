"""Testes offline de medidor.py: contagem de chamadas ao Gemini e limite diario."""
import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

pytest.importorskip("langchain_core")
pytz = pytest.importorskip("pytz")

from medidor import ContadorLLM, UsoDiario, cota_diaria_esgotada  # noqa: E402


def resposta(entrada=10, saida=5, sem_uso=False):
    mensagem = SimpleNamespace(
        usage_metadata=None if sem_uso else {"input_tokens": entrada, "output_tokens": saida})
    return SimpleNamespace(generations=[[SimpleNamespace(message=mensagem)]])


# ------------------------------------------------------------- contador
def test_contador_soma_chamadas_e_tokens():
    c = ContadorLLM()
    c.on_llm_end(resposta(100, 20))
    c.on_llm_end(resposta(50, 10))
    f = c.foto()
    assert f["chamadas"] == 2 and f["tokens_entrada"] == 150 and f["tokens_saida"] == 30


def test_contador_aceita_resposta_sem_uso():
    c = ContadorLLM()
    c.on_llm_end(resposta(sem_uso=True))
    c.on_llm_end(SimpleNamespace(generations=None))
    c.on_llm_end(SimpleNamespace())
    assert c.foto()["chamadas"] == 3 and c.foto()["tokens_entrada"] == 0


def test_contador_conta_erros_e_429():
    c = ContadorLLM()
    c.on_llm_error(RuntimeError("429 Too Many Requests"))
    c.on_llm_error(RuntimeError("RESOURCE_EXHAUSTED"))
    c.on_llm_error(RuntimeError("timeout"))
    f = c.foto()
    assert f["erros"] == 3 and f["erros_429"] == 2 and f["chamadas"] == 0


def test_contador_e_seguro_com_varias_threads():
    c = ContadorLLM()

    def trabalho():
        for _ in range(200):
            c.on_llm_end(resposta(1, 1))

    fios = [threading.Thread(target=trabalho) for _ in range(8)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert c.foto()["chamadas"] == 1600 and c.foto()["tokens_entrada"] == 1600


def test_diferenca():
    c = ContadorLLM()
    antes = c.foto()
    c.on_llm_end(resposta(7, 3))
    d = ContadorLLM.diferenca(c.foto(), antes)
    assert d["chamadas"] == 1 and d["tokens_entrada"] == 7 and d["tokens_saida"] == 3


# ---------------------------------------------------------- cota diaria
@pytest.mark.parametrize("texto,esperado", [
    ("429 RESOURCE_EXHAUSTED. Quota exceeded for metric: "
     "generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 500, "
     "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier", True),
    ("You exceeded your current quota ... GenerateContentRequestsPerDay ...", True),
    ("429 daily quota exhausted", True),
    ("429 RESOURCE_EXHAUSTED ... GenerateRequestsPerMinutePerProjectPerModel-FreeTier", False),
    ("429 Too Many Requests, retry in 20s", False),
    ("ConnectionError: timed out", False),
    ("Quota exceeded for metric ... PerMinute ...", False),
    ("", False),
])
def test_cota_diaria_esgotada(texto, esperado):
    assert cota_diaria_esgotada(RuntimeError(texto)) is esperado


# --------------------------------------------------------- uso diario
def relogio(texto):
    return lambda: pytz.timezone("America/Los_Angeles").localize(
        datetime.strptime(texto, "%Y-%m-%d %H:%M"))


def test_uso_diario_acumula_e_guarda_em_arquivo(tmp_path):
    u = UsoDiario(tmp_path / "pasta" / "uso.json", limite=100, agora=relogio("2026-10-26 10:00"))
    assert u.chamadas_hoje() == 0
    assert u.registrar(30) == 30 and u.registrar(25) == 55
    assert UsoDiario(tmp_path / "pasta" / "uso.json", 100,
                     relogio("2026-10-26 23:59")).chamadas_hoje() == 55


def test_uso_diario_zera_no_dia_seguinte_do_pacifico(tmp_path):
    caminho = tmp_path / "uso.json"
    UsoDiario(caminho, 100, relogio("2026-10-26 23:59")).registrar(90)
    amanha = UsoDiario(caminho, 100, relogio("2026-10-27 00:01"))
    assert amanha.chamadas_hoje() == 0 and not amanha.esgotado()


def test_limites(tmp_path):
    u = UsoDiario(tmp_path / "u.json", limite=100, agora=relogio("2026-10-26 10:00"))
    u.registrar(79)
    assert not u.perto_do_limite() and not u.esgotado()
    u.registrar(1)
    assert u.perto_do_limite() and not u.esgotado()
    u.registrar(20)
    assert u.esgotado()


def test_limite_zero_desliga_o_controle(tmp_path):
    u = UsoDiario(tmp_path / "u.json", limite=0, agora=relogio("2026-10-26 10:00"))
    u.registrar(10_000)
    assert not u.esgotado() and not u.perto_do_limite()


def test_arquivo_corrompido_ou_antigo_recomeca_do_zero(tmp_path):
    caminho = tmp_path / "u.json"
    caminho.write_text("isto nao e json", encoding="utf-8")
    u = UsoDiario(caminho, 100, relogio("2026-10-26 10:00"))
    assert u.chamadas_hoje() == 0 and u.registrar(3) == 3
    caminho.write_text(json.dumps({"dia": "2026-10-26", "chamadas": "muitas"}), encoding="utf-8")
    assert u.chamadas_hoje() == 0


def test_registrar_ignora_negativos(tmp_path):
    u = UsoDiario(tmp_path / "u.json", 100, relogio("2026-10-26 10:00"))
    u.registrar(5)
    assert u.registrar(-3) == 5

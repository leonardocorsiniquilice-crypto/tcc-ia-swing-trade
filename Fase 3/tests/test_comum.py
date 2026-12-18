"""Testes offline de comum.py: lista de acoes, chaves escondidas e preparo do ambiente."""
import os
import sys
from pathlib import Path

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from comum import (  # noqa: E402
    ATIVOS_PADRAO,
    decimal_do_env,
    esconder_chaves,
    inteiro_do_env,
    limpar_exemplos_do_env,
    lista_de_ativos,
    preparar_ambiente,
    sec_agente_e_exemplo,
    ticker_valido,
    vazia,
)


def test_as_sete_magnificas_na_ordem():
    assert ATIVOS_PADRAO == ("AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA")


# ------------------------------------------------------------------ vazia
@pytest.mark.parametrize("valor,esperado", [
    (None, True), ("", True), ("   ", True), ("cole_aqui", True), ("COLE_AQUI", True),
    ("sua_chave", True), ("seu_numero", True), ("AIzaSyAbc123", False), ("PKABC", False)])
def test_vazia(valor, esperado):
    assert vazia(valor) is esperado


@pytest.mark.parametrize("valor,esperado", [
    ("", True), (None, True), ("Seu Nome seu@email.com", True), ("seu nome", True),
    ("cole_aqui", True), ("Maria Silva maria@exemplo.com", False)])
def test_sec_agente_e_exemplo(valor, esperado):
    assert sec_agente_e_exemplo(valor) is esperado


# --------------------------------------------------------------- chaves
def test_esconder_chaves(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "AIzaSyChaveSecreta123")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "segredoalpaca456")
    monkeypatch.setenv("FRED_API_KEY", "abcdef0123456789abcdef0123456789")
    texto = ("erro AIzaSyChaveSecreta123 e segredoalpaca456 e "
             "abcdef0123456789abcdef0123456789 fim")
    saida = esconder_chaves(texto)
    assert "AIza" not in saida and "segredoalpaca" not in saida and "abcdef01" not in saida
    assert saida == "erro *** e *** e *** fim"


def test_esconder_chaves_ignora_valores_curtos(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "abc")
    assert esconder_chaves("abc abc") == "abc abc"


# ------------------------------------------------------------- tickers
@pytest.mark.parametrize("t,ok", [("AAPL", True), ("BRK.B", True), ("BF-B", True),
                                  ("aapl", False), ("", False), ("1ABC", False),
                                  ("A B", False), ("../x", False), ("TOOLONGTICKER1", False)])
def test_ticker_valido(t, ok):
    assert ticker_valido(t) is ok


def test_lista_padrao_sao_as_sete():
    assert lista_de_ativos([], None) == list(ATIVOS_PADRAO)
    assert lista_de_ativos([], "  ") == list(ATIVOS_PADRAO)


def test_linha_de_comando_vence_o_env():
    assert lista_de_ativos(["tsla", "nvda"], "AAPL,MSFT") == ["TSLA", "NVDA"]


def test_env_separado_por_virgula_sem_repetidas():
    assert lista_de_ativos([], " aapl, msft ,AAPL,,tsla") == ["AAPL", "MSFT", "TSLA"]


@pytest.mark.parametrize("ruim", [["../x"], ["A B"], ["1"]])
def test_ticker_estranho_da_erro(ruim):
    with pytest.raises(ValueError):
        lista_de_ativos(ruim, None)


def test_lista_vazia_da_erro():
    with pytest.raises(ValueError):
        lista_de_ativos([" "], None)


# ---------------------------------------------------------------- numeros
def test_inteiro_e_decimal_do_env(monkeypatch):
    monkeypatch.setenv("X_INT", "42")
    monkeypatch.setenv("X_DEC", "1.234,5")
    monkeypatch.setenv("X_DEC2", "7,5")
    assert inteiro_do_env("X_INT", 1) == 42
    assert inteiro_do_env("NAO_EXISTE", 9) == 9
    monkeypatch.setenv("X_INT", "abc")
    assert inteiro_do_env("X_INT", 5) == 5
    assert decimal_do_env("X_DEC2", 0) == 7.5
    assert decimal_do_env("X_DEC", 3.0) == 3.0          # formato estranho volta ao padrao
    assert decimal_do_env("NAO_EXISTE", 1000.0) == 1000.0


# --------------------------------------------------------------- ambiente
def test_exemplos_do_env_sao_apagados(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "cole_aqui")
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Seu Nome seu@email.com")
    limpar_exemplos_do_env()
    for nome in ("FRED_API_KEY", "ALPHA_VANTAGE_API_KEY", "SEC_EDGAR_USER_AGENT"):
        assert nome not in os.environ


def test_valores_reais_do_env_ficam(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "abcdef0123456789abcdef0123456789")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Maria Silva maria@exemplo.com")
    limpar_exemplos_do_env()
    assert os.environ["FRED_API_KEY"].startswith("abcdef")
    assert os.environ["SEC_EDGAR_USER_AGENT"] == "Maria Silva maria@exemplo.com"


def test_preparar_ambiente(tmp_path, monkeypatch):
    pytest.importorskip("dotenv")
    for nome in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "TRADINGAGENTS_RESULTS_DIR",
                 "TRADINGAGENTS_CACHE_DIR", "TRADINGAGENTS_MEMORY_LOG_PATH",
                 "TRADINGAGENTS_NO_UPDATE_CHECK", "FRED_API_KEY"):
        monkeypatch.delenv(nome, raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=chave-do-gemini\nFRED_API_KEY=cole_aqui\n",
                                   encoding="utf-8")
    preparar_ambiente(tmp_path)
    assert os.environ["GOOGLE_API_KEY"] == "chave-do-gemini"
    assert "GEMINI_API_KEY" not in os.environ        # evita o aviso "Both ... are set"
    assert os.environ["TRADINGAGENTS_RESULTS_DIR"] == str(tmp_path / "resultados")
    assert os.environ["TRADINGAGENTS_CACHE_DIR"] == str(tmp_path / "cache")
    assert os.environ["TRADINGAGENTS_MEMORY_LOG_PATH"] == str(
        tmp_path / "memoria" / "trading_memory.md")
    assert os.environ["TRADINGAGENTS_NO_UPDATE_CHECK"] == "1"
    assert "FRED_API_KEY" not in os.environ
    # limpeza do que o preparo criou
    for nome in ("GOOGLE_API_KEY", "TRADINGAGENTS_RESULTS_DIR", "TRADINGAGENTS_CACHE_DIR",
                 "TRADINGAGENTS_MEMORY_LOG_PATH", "TRADINGAGENTS_NO_UPDATE_CHECK",
                 "GEMINI_API_KEY"):
        monkeypatch.delenv(nome, raising=False)


def test_google_api_key_tem_prioridade(tmp_path, monkeypatch):
    pytest.importorskip("dotenv")
    monkeypatch.setenv("GOOGLE_API_KEY", "ja-existente")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=outra\n", encoding="utf-8")
    preparar_ambiente(tmp_path)
    assert os.environ["GOOGLE_API_KEY"] == "ja-existente"
    for nome in ("TRADINGAGENTS_RESULTS_DIR", "TRADINGAGENTS_CACHE_DIR",
                 "TRADINGAGENTS_MEMORY_LOG_PATH", "TRADINGAGENTS_NO_UPDATE_CHECK",
                 "GEMINI_API_KEY"):
        monkeypatch.delenv(nome, raising=False)

"""
Testes offline de verificar_tudo.py: rede, Alpaca, Gemini e Yahoo sao DE MENTIRA.
Confere os avisos/falhas e que nenhuma chave aparece na tela.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

pytest.importorskip("dotenv")
pytest.importorskip("pytz")

import verificar_tudo as v  # noqa: E402

CHAVE_GOOGLE = "AIzaSyGoogleSecretaXYZ"
CHAVE_ALPACA = "PKALPACAKEY123456"
SEGREDO_ALPACA = "alpacasegredo987654"
CHAVE_FRED = "0123456789abcdef0123456789abcdef"


class CorretoraFalsa:
    falha_conexao = None
    esperada = "PA123"
    sem_preco = ()

    def __init__(self):
        if CorretoraFalsa.falha_conexao:
            raise CorretoraFalsa.falha_conexao

    def conta(self):
        return {"numero": "PA123", "status": "ACTIVE", "caixa": 100000.0,
                "patrimonio": 100000.0, "bloqueada": False}

    def posicoes(self):
        return {}

    def relogio(self):
        agora = datetime.now(timezone.utc)
        return {"aberto": False, "proxima_abertura": agora, "proximo_fechamento": agora}

    def ultimo_preco(self, ativo):
        return None if ativo in CorretoraFalsa.sem_preco else 100.0

    def dia_de_pregao(self, dia):
        return True


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch, tmp_path):
    CorretoraFalsa.falha_conexao, CorretoraFalsa.sem_preco = None, ()
    for nome in ("GOOGLE_API_KEY", "ALPACA_API_KEY", "ALPACA_SECRET_KEY", "ALPACA_CONTA_ESPERADA",
                 "SEC_EDGAR_USER_AGENT", "FRED_API_KEY", "MODELO_GEMINI"):
        monkeypatch.delenv(nome, raising=False)
    (tmp_path / ".env").write_text("# teste\n", encoding="utf-8")


def tudo_certo(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", CHAVE_GOOGLE)
    monkeypatch.setenv("ALPACA_API_KEY", CHAVE_ALPACA)
    monkeypatch.setenv("ALPACA_SECRET_KEY", SEGREDO_ALPACA)
    monkeypatch.setenv("ALPACA_CONTA_ESPERADA", "PA123")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Maria Silva maria@exemplo.com")
    monkeypatch.setenv("FRED_API_KEY", CHAVE_FRED)


FICHA = (Path(__file__).resolve().parent.parent / "materiais" / "ficha_academica.md")


def painel_ok():
    return {"erros": {}, "regime_spy": {"prob_agitado": 0.12}, "risco_5d": {"var95": 41.0}}


def balancos_ok():
    return {a: {"lucro": {"bruta_ativos": 0.3, "faltando": []},
                "resultado": {"data": "2026-11-19", "passou": False, "dias_uteis": 18}}
            for a in v.ATIVOS_PADRAO}


def contexto(tmp_path, status=None, erros=None, gemini=None, yahoo=None, python=(3, 14, 6),
             painel=None, com_ficha=True, balancos=None):
    """status: {parte-da-url: codigo}; erros: {parte-da-url: excecao}."""
    status, erros, chamadas = status or {}, erros or {}, []
    if com_ficha:
        (tmp_path / "materiais").mkdir(exist_ok=True)
        (tmp_path / "materiais" / "ficha_academica.md").write_text(
            FICHA.read_text(encoding="utf-8"), encoding="utf-8")

    def http(url, headers=None, params=None, timeout=20):
        chamadas.append((url, headers, params))
        for parte, erro in erros.items():
            if parte in url:
                raise erro
        for parte, codigo in status.items():
            if parte in url:
                return SimpleNamespace(status_code=codigo)
        return SimpleNamespace(status_code=200)

    def gemini_ok(modelo):
        return "ok"

    ctx = SimpleNamespace(http=http, gemini=gemini or gemini_ok, yahoo=yahoo or (lambda: 5),
                          painel=painel or painel_ok, balancos=balancos or balancos_ok,
                          python=python, pasta=tmp_path)
    ctx.chamadas = chamadas
    return ctx


def achar(rel, titulo):
    achados = [i for i in rel.itens if i[1] == titulo]
    assert achados, f"sem item {titulo!r}; itens: {[i[1] for i in rel.itens]}"
    return achados[0]


def niveis(rel):
    return {i[1]: i[0] for i in rel.itens}


# ------------------------------------------------------------ tudo certo
def test_tudo_certo_nao_tem_falha_nem_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert rel.contar(v.FALHA) == 0, [i for i in rel.itens if i[0] == v.FALHA]
    avisos = [i[1] for i in rel.itens if i[0] == v.AVISO]
    assert avisos == [], avisos
    assert niveis(rel)["Alpaca - conexao"] == v.OK
    assert niveis(rel)["Gemini"] == v.OK
    assert "conta PA123" in achar(rel, "Alpaca - conexao")[2]


def test_o_gemini_e_testado_com_o_modelo_do_env(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.setenv("MODELO_GEMINI", "modelo-x")
    vistos = []
    ctx = contexto(tmp_path, gemini=lambda m: vistos.append(m) or "ok")
    v.verificar(ctx, CorretoraFalsa, imprimir=False)
    assert vistos == ["modelo-x"]


# ------------------------------------------------------------------ chaves
def test_chaves_faltando_sao_falha_e_pula_as_conexoes(tmp_path):
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    n = niveis(rel)
    assert n["GOOGLE_API_KEY"] == v.FALHA and n["ALPACA_API_KEY"] == v.FALHA
    assert n["ALPACA_SECRET_KEY"] == v.FALHA
    assert n["Alpaca - conexao"] == v.AVISO and n["Gemini"] == v.AVISO
    assert "aistudio.google.com/apikey" in achar(rel, "GOOGLE_API_KEY")[3]


def test_texto_de_exemplo_conta_como_vazio(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "cole_sua_chave_aqui")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["GOOGLE_API_KEY"] == v.FALHA


def test_chave_alpaca_que_nao_e_paper_gera_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.setenv("ALPACA_API_KEY", "AKREAL12345678")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    item = [i for i in rel.itens if i[1] == "ALPACA_API_KEY" and i[0] == v.AVISO]
    assert item and "PK" in item[0][2]


def test_conta_esperada_vazia_e_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.delenv("ALPACA_CONTA_ESPERADA")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["ALPACA_CONTA_ESPERADA"] == v.AVISO
    assert rel.contar(v.FALHA) == 0


def test_user_agent_da_sec_de_exemplo_vira_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["SEC_EDGAR_USER_AGENT"] == v.AVISO


def test_sem_chave_do_fred_e_aviso_e_nao_consulta_o_fred(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.delenv("FRED_API_KEY")
    ctx = contexto(tmp_path)
    rel = v.verificar(ctx, CorretoraFalsa, imprimir=False)
    assert niveis(rel)["FRED_API_KEY"] == v.AVISO
    assert not any("stlouisfed" in c[0] for c in ctx.chamadas)
    assert "fred.stlouisfed.org/docs/api/api_key.html" in achar(rel, "FRED_API_KEY")[3]


def test_com_chave_do_fred_consulta_e_aceita(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    ctx = contexto(tmp_path)
    rel = v.verificar(ctx, CorretoraFalsa, imprimir=False)
    chamadas = [c for c in ctx.chamadas if "stlouisfed" in c[0]]
    assert len(chamadas) == 1 and chamadas[0][2]["api_key"] == CHAVE_FRED
    assert niveis(rel)["FRED (macroeconomia)"] == v.OK


def test_fred_recusa_a_chave(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, status={"stlouisfed": 400}), CorretoraFalsa,
                      imprimir=False)
    assert niveis(rel)["FRED (macroeconomia)"] == v.AVISO
    assert "400" in achar(rel, "FRED (macroeconomia)")[2]


# ------------------------------------------------------------------ Alpaca
def test_alpaca_chaves_erradas(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    CorretoraFalsa.falha_conexao = RuntimeError("401 Unauthorized: " + CHAVE_ALPACA)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Alpaca - conexao")
    assert item[0] == v.FALHA and "PAPER" in item[3]


def test_alpaca_conta_diferente_da_esperada(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.setenv("ALPACA_CONTA_ESPERADA", "PA999")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Alpaca - conta esperada"] == v.FALHA


def test_alpaca_sem_preco_de_alguma_acao_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    CorretoraFalsa.sem_preco = ("TSLA", "META")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Alpaca - precos das 7 acoes")
    assert item[0] == v.FALHA and "TSLA" in item[2] and "META" in item[2]


# ------------------------------------------------------------------ Gemini
@pytest.mark.parametrize("erro,trecho", [
    ("400 API_KEY_INVALID. API key not valid", "invalida"),
    ("404 models/xyz is not found for API version", "MODELO_GEMINI"),
    ("429 RESOURCE_EXHAUSTED quota", "meia-noite"),
    ("ConnectionError: Max retries exceeded", "internet"),
])
def test_gemini_com_erro_explica_o_que_fazer(monkeypatch, tmp_path, erro, trecho):
    tudo_certo(monkeypatch)

    def ruim(modelo):
        raise RuntimeError(erro + " " + CHAVE_GOOGLE)

    rel = v.verificar(contexto(tmp_path, gemini=ruim), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Gemini")
    assert item[0] == v.FALHA and trecho in item[3]
    assert CHAVE_GOOGLE not in item[2]


# ------------------------------------------------------------ fontes de dados
def test_yahoo_vazio_ou_com_erro_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, yahoo=lambda: 0), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Yahoo Finance (precos/noticias)"] == v.FALHA

    def quebra():
        raise RuntimeError("Too Many Requests")

    rel = v.verificar(contexto(tmp_path, yahoo=quebra), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Yahoo Finance (precos/noticias)"] == v.FALHA


def test_fontes_opcionais_fora_do_ar_sao_so_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    status = {"data.sec.gov": 403, "stocktwits": 403, "reddit": 429}
    rel = v.verificar(contexto(tmp_path, status=status), CorretoraFalsa, imprimir=False)
    n = niveis(rel)
    assert n["SEC EDGAR (balancos)"] == v.AVISO and n["StockTwits (sentimento)"] == v.AVISO
    assert n["Reddit (sentimento)"] == v.AVISO
    assert rel.contar(v.FALHA) == 0


def test_polymarket_bloqueada_explica_o_brasil(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    erro = {"polymarket": ConnectionError("getaddrinfo failed")}
    rel = v.verificar(contexto(tmp_path, erros=erro), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Polymarket (mercados de previsao)")
    assert item[0] == v.AVISO and "Brasil" in item[3] and "ignorar" in item[3]
    assert rel.contar(v.FALHA) == 0


def test_polymarket_com_outro_erro_nao_culpa_o_brasil(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, status={"polymarket": 500}), CorretoraFalsa,
                      imprimir=False)
    assert "Brasil" not in achar(rel, "Polymarket (mercados de previsao)")[3]


def test_sec_usa_o_user_agent_do_usuario_ou_o_padrao(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    ctx = contexto(tmp_path)
    v.verificar(ctx, CorretoraFalsa, imprimir=False)
    sec = [c for c in ctx.chamadas if "sec.gov" in c[0]]
    assert len(sec) == 2
    assert all(c[1]["User-Agent"] == "Maria Silva maria@exemplo.com" for c in sec)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT")
    ctx = contexto(tmp_path)
    v.verificar(ctx, CorretoraFalsa, imprimir=False)
    assert all("contact@example.com" in c[1]["User-Agent"]
               for c in ctx.chamadas if "sec.gov" in c[0])


def test_reddit_e_stocktwits_usam_o_user_agent_oficial(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    ctx = contexto(tmp_path)
    v.verificar(ctx, CorretoraFalsa, imprimir=False)
    for parte in ("reddit.com", "stocktwits.com"):
        chamada = [c for c in ctx.chamadas if parte in c[0]][0]
        assert chamada[1]["User-Agent"].startswith("tradingagents/0.2")


# -------------------------------------------------------------- ambiente
def test_python_antigo_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, python=(3, 10, 0)), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Python"] == v.FALHA


def test_sem_arquivo_env_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    (tmp_path / ".env").unlink()
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Arquivo .env"] == v.FALHA


def test_memoria_antiga_gera_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    (tmp_path / "memoria").mkdir()
    (tmp_path / "memoria" / "trading_memory.md").write_text("decisao antiga", encoding="utf-8")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Memoria dos agentes"] == v.AVISO


def test_pasta_nao_gravavel_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    (tmp_path / "resultados").write_text("sou um arquivo, nao uma pasta", encoding="utf-8")
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["Pasta resultados"] == v.FALHA


# ------------------------------------------------------------- na tela
def test_nenhuma_chave_aparece_na_tela(monkeypatch, tmp_path, capsys):
    tudo_certo(monkeypatch)
    CorretoraFalsa.falha_conexao = RuntimeError(f"401 {CHAVE_ALPACA} {SEGREDO_ALPACA}")

    def ruim(modelo):
        raise RuntimeError(f"key {CHAVE_GOOGLE} invalida")

    v.verificar(contexto(tmp_path, gemini=ruim,
                         erros={"stlouisfed": RuntimeError(f"url com {CHAVE_FRED}")}),
                CorretoraFalsa, imprimir=True)
    tela = capsys.readouterr().out
    assert "[FALHA] Gemini" in tela and "[OK]" in tela
    for segredo in (CHAVE_GOOGLE, CHAVE_ALPACA, SEGREDO_ALPACA, CHAVE_FRED):
        assert segredo not in tela


def test_main_devolve_1_com_falha_e_0_sem(monkeypatch, tmp_path, capsys):
    rel_ruim = v.Relatorio(imprimir=False)
    rel_ruim.add(v.FALHA, "x")
    rel_bom = v.Relatorio(imprimir=False)
    rel_bom.add(v.AVISO, "ALPACA_CONTA_ESPERADA")
    monkeypatch.setattr(v, "preparar_ambiente", lambda pasta: None)
    monkeypatch.setattr(v, "verificar", lambda: rel_ruim)
    assert v.main() == 1
    monkeypatch.setattr(v, "verificar", lambda: rel_bom)
    assert v.main() == 0
    assert "--enviar" in capsys.readouterr().out


def test_erro_de_rede_no_gemini_nao_culpa_a_chave(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)

    def ruim(modelo):
        raise RuntimeError("ProxyError: 403 Forbidden")

    rel = v.verificar(contexto(tmp_path, gemini=ruim), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Gemini")
    assert item[0] == v.FALHA and "internet" in item[3] and "invalida" not in item[3]


def test_sec_sem_rede_nao_fala_de_email(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, erros={"www.sec.gov": ConnectionError("sem rede")}),
                      CorretoraFalsa, imprimir=False)
    item = achar(rel, "SEC EDGAR (lista de tickers)")
    assert item[0] == v.AVISO and "Sem conexao" in item[3] and "e-mail" not in item[3]


def test_sec_recusada_pede_o_email(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, status={"www.sec.gov": 403}), CorretoraFalsa,
                      imprimir=False)
    assert "e-mail" in achar(rel, "SEC EDGAR (lista de tickers)")[3]


@pytest.mark.parametrize("valor,nivel", [("1000", v.OK), ("1000,00", v.OK), ("5000", v.AVISO),
                                         ("abc", v.FALHA), ("0", v.FALHA)])
def test_valor_da_compra_no_env(monkeypatch, tmp_path, valor, nivel):
    tudo_certo(monkeypatch)
    monkeypatch.setenv("POSITION_SIZE_USD", valor)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert niveis(rel)["POSITION_SIZE_USD"] == nivel


def test_sem_valor_no_env_nao_diz_nada(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    assert "POSITION_SIZE_USD" not in niveis(rel)


# ---------------------------------------------------------- camada academica (Fase 3)
def test_ficha_e_painel_ok(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    ficha = achar(rel, "Ficha academica")
    assert ficha[0] == v.OK and "F3-v3" in ficha[2]
    painel = achar(rel, "Painel academico (TSLA)")
    assert painel[0] == v.OK and "regime agitado do SPY 12%" in painel[2] and "US$ 41" in painel[2]
    assert niveis(rel)["statsmodels"] == v.OK and niveis(rel)["arch"] == v.OK


def test_sem_ficha_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path, com_ficha=False), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Ficha academica")
    assert item[0] == v.FALHA and "ficha_academica.md" in item[3]


def test_painel_sem_precos_e_falha_e_parcial_e_aviso(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    sem_precos = lambda: {"erros": {"precos": "ConnectionError: yahoo"}}  # noqa: E731
    rel = v.verificar(contexto(tmp_path, painel=sem_precos), CorretoraFalsa, imprimir=False)
    assert achar(rel, "Painel academico (TSLA)")[0] == v.FALHA
    parcial = lambda: {"erros": {"balancos": "x"}, "regime_spy": {"prob_agitado": 0.5}}  # noqa
    rel = v.verificar(contexto(tmp_path, painel=parcial), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Painel academico (TSLA)")
    assert item[0] == v.AVISO and "balancos" in item[2]

    def quebra():
        raise RuntimeError("sem internet")
    rel = v.verificar(contexto(tmp_path, painel=quebra), CorretoraFalsa, imprimir=False)
    assert achar(rel, "Painel academico (TSLA)")[0] == v.FALHA


def test_biblioteca_de_calculo_faltando_e_falha(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    monkeypatch.setitem(sys.modules, "arch", None)          # import arch -> ImportError
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    item = achar(rel, "arch")
    assert item[0] == v.FALHA and "pip install statsmodels arch" in item[3]


def test_painel_incompleto_por_falta_de_biblioteca_explica_a_causa(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    real = v.importlib.util.find_spec
    monkeypatch.setattr(v.importlib.util, "find_spec",
                        lambda nome, *a: None if nome == "statsmodels" else real(nome, *a))
    parcial = lambda: {"erros": {"regime_spy": "x", "regime_acao": "y"}}  # noqa: E731
    rel = v.verificar(contexto(tmp_path, painel=parcial), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Painel academico (TSLA)")
    assert item[0] == v.AVISO and item[2].startswith("indisponivel hoje: regime_acao")
    assert "statsmodels" in item[3] and "pip install statsmodels arch" in item[3]


def test_balancos_e_resultados_das_7_acoes(monkeypatch, tmp_path):
    tudo_certo(monkeypatch)
    rel = v.verificar(contexto(tmp_path), CorretoraFalsa, imprimir=False)
    item = achar(rel, "Balancos e resultados (7 acoes)")
    assert item[0] == v.OK and "NVDA 2026-11-19" in item[2] and "completa nas 7" in item[2]

    def amzn_incompleta():
        dados = balancos_ok()
        dados["AMZN"]["lucro"] = {"faltando": ["sem a conta Gross Profit"]}
        dados["TSLA"] = {"lucro": {"faltando": []}, "erro_resultado": "TimeoutError: yahoo"}
        dados["META"]["resultado"] = {"data": "2026-10-29", "passou": True}
        return dados
    rel = v.verificar(contexto(tmp_path, balancos=amzn_incompleta), CorretoraFalsa,
                      imprimir=False)
    item = achar(rel, "Balancos e resultados (7 acoes)")
    assert item[0] == v.AVISO
    assert "AMZN lucratividade: sem a conta Gross Profit" in item[2]
    assert "TSLA resultado: TimeoutError" in item[2] and "META (ultima 2026-10-29" in item[2]

    def quebrado():
        raise ConnectionError("sem rede")
    rel = v.verificar(contexto(tmp_path, balancos=quebrado), CorretoraFalsa, imprimir=False)
    assert achar(rel, "Balancos e resultados (7 acoes)")[0] == v.AVISO

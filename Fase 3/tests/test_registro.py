"""Testes offline de registro.py: CSV de decisoes, JSON de auditoria e cache do dia."""
import csv
import json
import sys
from pathlib import Path

import pytest

_aqui = Path(__file__).resolve().parent
sys.path.insert(0, str(_aqui))
sys.path.insert(0, str(_aqui.parent))

from registro import (  # noqa: E402
    CAMPOS_LOG,
    SCHEMA,
    buscar_analise_salva,
    gravar_log,
    salvar_json,
    secao_do_gestor,
)

FASE1 = ["run_id", "timestamp", "symbol", "model", "action", "confidence", "ref_price",
         "stop_loss", "take_profit", "qty_ordered", "reasoning", "analysis", "qty_before",
         "order_status", "order_id"]


def linha(**extras):
    base = {c: "" for c in CAMPOS_LOG}
    base.update(extras)
    return base


def ler(caminho):
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def test_as_15_colunas_da_fase1_vem_primeiro_e_na_mesma_ordem():
    assert CAMPOS_LOG[:15] == FASE1
    assert len(CAMPOS_LOG) == len(set(CAMPOS_LOG))
    for extra in ("stop_source", "target_source", "risk_reward", "analysis_reused",
                  "llm_calls", "account_number", "audit_file", "rating"):
        assert extra in CAMPOS_LOG


# --------------------------------------------------------- secao do gestor
TEXTO = ("**Rating**: Buy\n\n**Executive Summary**: Compra\ncom disciplina.\n\n"
         "**Investment Thesis**: Tese longa\ncom varias linhas.\n\n**Price Target**: 215\n")


def test_secao_do_gestor():
    assert secao_do_gestor(TEXTO, "Executive Summary") == "Compra com disciplina."
    assert secao_do_gestor(TEXTO, "Investment Thesis") == "Tese longa com varias linhas."
    assert secao_do_gestor(TEXTO, "Price Target") == "215"


@pytest.mark.parametrize("texto", ["", None, "sem rotulos aqui"])
def test_secao_ausente(texto):
    assert secao_do_gestor(texto, "Executive Summary") == ""


# --------------------------------------------------------------- CSV
def test_cria_o_csv_com_cabecalho_e_bom(tmp_path):
    caminho = tmp_path / "log.csv"
    gravar_log(caminho, linha(symbol="TSLA", reasoning="Ação, com vírgula; e \"aspas\""))
    assert caminho.read_bytes().startswith(b"\xef\xbb\xbf")
    linhas = ler(caminho)
    assert len(linhas) == 1 and linhas[0]["symbol"] == "TSLA"
    assert linhas[0]["reasoning"] == 'Ação, com vírgula; e "aspas"'


def test_acrescenta_sem_repetir_cabecalho_nem_bom(tmp_path):
    caminho = tmp_path / "log.csv"
    gravar_log(caminho, linha(symbol="AAPL"))
    gravar_log(caminho, linha(symbol="MSFT"))
    assert [x["symbol"] for x in ler(caminho)] == ["AAPL", "MSFT"]
    assert caminho.read_bytes().count(b"\xef\xbb\xbf") == 1


def test_cabecalho_diferente_guarda_o_arquivo_antigo(tmp_path):
    caminho = tmp_path / "log.csv"
    caminho.write_text("a,b\n1,2\n", encoding="utf-8")
    gravar_log(caminho, linha(symbol="AAPL"))
    assert (tmp_path / "log_versao_antiga.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"
    assert [x["symbol"] for x in ler(caminho)] == ["AAPL"]
    caminho.write_text("c,d\n", encoding="utf-8")
    gravar_log(caminho, linha(symbol="MSFT"))
    assert (tmp_path / "log_versao_antiga2.csv").exists()


def test_campo_desconhecido_e_recusado(tmp_path):
    with pytest.raises(ValueError):
        gravar_log(tmp_path / "log.csv", {**linha(), "inventado": "x"})


# --------------------------------------------------------------- JSON
def pacote(ativo="TSLA", data="2026-10-26", **extras):  # noqa: F811
    base = {"schema": SCHEMA, "status_analise": "ok", "ativo": ativo, "data_analise": data,
            "resumo": {"nota": "Buy"}, "relatorios": {"market_report": "m"}}
    base.update(extras)
    return base


def test_salvar_json_e_atomico_e_sem_sobra(tmp_path):
    caminho = tmp_path / "sub" / "a.json"
    salvar_json(caminho, {"x": "ação", "y": [1, 2]})
    assert json.loads(caminho.read_text(encoding="utf-8")) == {"x": "ação", "y": [1, 2]}
    assert not list((tmp_path / "sub").glob("*.tmp"))
    salvar_json(caminho, {"x": 2})
    assert json.loads(caminho.read_text(encoding="utf-8")) == {"x": 2}


def test_salvar_json_aceita_tipos_estranhos(tmp_path):
    from datetime import datetime
    salvar_json(tmp_path / "a.json", {"quando": datetime(2026, 10, 26)})
    assert "2026-10-26" in (tmp_path / "a.json").read_text(encoding="utf-8")


# ----------------------------------------------------------- cache do dia
def test_acha_a_analise_mais_recente_do_dia(tmp_path):
    salvar_json(tmp_path / "TSLA_2026-10-26_20261026-180000.json", pacote(run_id="antiga"))
    salvar_json(tmp_path / "TSLA_2026-10-26_20261026-190000.json", pacote(run_id="nova"))
    caminho, p = buscar_analise_salva(tmp_path, "TSLA", "2026-10-26")
    assert p["run_id"] == "nova" and caminho.name.endswith("190000.json")


def test_nao_confunde_acao_nem_dia(tmp_path):
    salvar_json(tmp_path / "TSLA_2026-10-26_x.json", pacote())
    assert buscar_analise_salva(tmp_path, "AAPL", "2026-10-26") == (None, None)
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-27") == (None, None)


@pytest.mark.parametrize("extras", [
    {"status_analise": "erro"}, {"schema": 1}, {"resumo": None}, {"relatorios": "x"},
    {"ativo": "AAPL"}, {"data_analise": "2026-10-25"}])
def test_analise_incompleta_ou_de_outra_versao_nao_serve(tmp_path, extras):
    salvar_json(tmp_path / "TSLA_2026-10-26_x.json", pacote(**extras))
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26") == (None, None)


def test_pula_arquivo_estragado_e_usa_o_anterior(tmp_path):
    salvar_json(tmp_path / "TSLA_2026-10-26_a.json", pacote(run_id="boa"))
    (tmp_path / "TSLA_2026-10-26_b.json").write_text("{quebrado", encoding="utf-8")
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26")[1]["run_id"] == "boa"


def test_arquivo_de_erro_nao_e_reaproveitado(tmp_path):
    salvar_json(tmp_path / "TSLA_2026-10-26_x_erro.json",
                {"schema": SCHEMA, "status_analise": "erro", "ativo": "TSLA"})
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26") == (None, None)


def test_pasta_inexistente(tmp_path):
    assert buscar_analise_salva(tmp_path / "nao_existe", "TSLA", "2026-10-26") == (None, None)


# ---------------------------------------------------- analise da noite
from registro import buscar_analise_noite  # noqa: E402


def _salvar(tmp_path, nome, **extras):
    salvar_json(tmp_path / nome, pacote(**extras))


def test_acha_a_noite_do_pregao_anterior(tmp_path):
    _salvar(tmp_path, "TSLA_2026-10-23_a.json", data="2026-10-23", etapa="noite", run_id="sexta")
    _salvar(tmp_path, "TSLA_2026-10-26_a.json", data="2026-10-26", etapa="noite", run_id="seg")
    _salvar(tmp_path, "TSLA_2026-10-27_a.json", data="2026-10-27", etapa="manha", run_id="ter")
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27")[1]["run_id"] == "seg"
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27", "2026-10-26")[1]["run_id"] == "seg"
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-26", "2026-10-23")[1]["run_id"] == "sexta"


def test_noite_desatualizada_ou_velha_nao_serve(tmp_path):
    _salvar(tmp_path, "TSLA_2026-10-20_a.json", data="2026-10-20", etapa="noite")
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27") == (None, None)       # 7 dias
    _salvar(tmp_path, "TSLA_2026-10-23_a.json", data="2026-10-23", etapa="noite")
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27", "2026-10-26") == (None, None)


def test_reanalise_da_manha_nao_conta_como_noite(tmp_path):
    _salvar(tmp_path, "TSLA_2026-10-26_a.json", data="2026-10-26", etapa="manha")
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27") == (None, None)
    _salvar(tmp_path, "TSLA_2026-10-26_b.json", data="2026-10-26")                  # sem etapa
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-10-27")[0].name.endswith("_b.json")


def test_filtro_de_etapa_na_busca_do_dia(tmp_path):
    _salvar(tmp_path, "TSLA_2026-10-26_a.json", etapa="manha", run_id="m")
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26", ("noite",)) == (None, None)
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26", ("manha",))[1]["run_id"] == "m"
    assert buscar_analise_salva(tmp_path, "TSLA", "2026-10-26")[1]["run_id"] == "m"


def test_rodada_de_domingo_serve_para_a_manha_de_segunda(tmp_path):
    _salvar(tmp_path, "TSLA_2026-10-30_a.json", data="2026-10-30", etapa="noite", run_id="sexta")
    _salvar(tmp_path, "TSLA_2026-11-01_a.json", data="2026-11-01", etapa="noite", run_id="domingo")
    _salvar(tmp_path, "TSLA_2026-11-02_a.json", data="2026-11-02", etapa="noite", run_id="seg")
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-11-02", "2026-10-30")[1]["run_id"] \
        == "domingo"
    (tmp_path / "TSLA_2026-11-01_a.json").unlink()                 # sem a de domingo: a de sexta
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-11-02", "2026-10-30")[1]["run_id"] \
        == "sexta"
    # na terca, a de domingo (anterior ao pregao de segunda) nao serve
    _salvar(tmp_path, "TSLA_2026-11-01_b.json", data="2026-11-01", etapa="noite", run_id="dom")
    (tmp_path / "TSLA_2026-11-02_a.json").unlink()
    assert buscar_analise_noite(tmp_path, "TSLA", "2026-11-03", "2026-11-02") == (None, None)

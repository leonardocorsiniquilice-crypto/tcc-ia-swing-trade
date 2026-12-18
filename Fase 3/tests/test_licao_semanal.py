"""
Testes da leitura da licao semanal (licao_semanal.py, igual nas 3 fases). Sem rede.
"""
import importlib.util
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("licao_semanal_teste", PASTA / "licao_semanal.py")
licao_semanal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(licao_semanal)

ARQ = ("SEMANA: 2026-10-26 a 2026-10-30\nVALIDA_DESDE: 2026-11-02\nIDIOMA: {idioma}\n---\n"
       "- Lesson one [Theme D].\n- Lesson two.\n")


def _escrever(pasta, idioma="en", texto=None):
    destino = pasta / "memoria" / "licao_semanal.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto if texto is not None else ARQ.format(idioma=idioma),
                       encoding="utf-8")
    return destino


def test_sem_arquivo_nao_ha_licao(tmp_path):
    assert licao_semanal.carregar(tmp_path, "2026-11-02") is None
    assert licao_semanal.bloco(None) == "" and licao_semanal.registro(None) is None


def test_licao_so_vale_a_partir_da_segunda(tmp_path):
    _escrever(tmp_path)
    assert licao_semanal.carregar(tmp_path, "2026-10-30") is None     # sexta: ainda nao
    lic = licao_semanal.carregar(tmp_path, "2026-11-02")
    assert lic["semana"] == "2026-10-26 a 2026-10-30" and len(lic["sha"]) == 12
    assert lic["texto"] == "- Lesson one [Theme D].\n- Lesson two."
    assert licao_semanal.carregar(tmp_path, "2026-11-10")["sha"] == lic["sha"]


def test_bloco_em_ingles_e_em_portugues(tmp_path):
    _escrever(tmp_path)
    b = licao_semanal.bloco(licao_semanal.carregar(tmp_path, "2026-11-02"))
    assert b.startswith("WEEKLY SELF-REVIEW OF THIS TEAM (week 2026-10-26 a 2026-10-30)")
    assert "not orders and not proven rules" in b and b.endswith("- Lesson two.")
    _escrever(tmp_path, idioma="pt")
    b = licao_semanal.bloco(licao_semanal.carregar(tmp_path, "2026-11-02"))
    assert b.startswith("AUTOAVALIAÇÃO SEMANAL DA SUA PRÓPRIA CARTEIRA")
    reg = licao_semanal.registro(licao_semanal.carregar(tmp_path, "2026-11-02"))
    assert set(reg) == {"semana", "valida_desde", "idioma", "sha", "versao_bloco", "texto"}
    assert licao_semanal.bloco(reg) == b                  # o registro remonta o mesmo bloco


def test_arquivo_ilegivel_ou_vazio_e_ignorado(tmp_path):
    _escrever(tmp_path, texto="sem separador")
    assert licao_semanal.carregar(tmp_path, "2026-11-02") is None
    _escrever(tmp_path, texto="SEMANA: x\nVALIDA_DESDE: 2026-11-02\n---\n   \n")
    assert licao_semanal.carregar(tmp_path, "2026-11-02") is None
    _escrever(tmp_path, texto="VALIDA_DESDE: 2026-11-02\n---\n- a\n")      # falta SEMANA
    assert licao_semanal.carregar(tmp_path, "2026-11-02") is None


def test_texto_enorme_e_cortado(tmp_path):
    _escrever(tmp_path, texto="SEMANA: s\nVALIDA_DESDE: 2026-11-02\n---\n" + "x" * 9000)
    assert len(licao_semanal.carregar(tmp_path, "2026-11-02")["texto"]) == \
        licao_semanal.LIMITE_CARACTERES


def test_grafo_com_licao_acrescenta_ao_contexto_oficial():
    class Oficial:
        def resolve_instrument_context(self, ticker, asset_type="stock", trade_date=None):
            return f"CONTEXTO {ticker}"
    Grafo = licao_semanal.classe_com_licao(Oficial)
    g = Grafo()
    assert g.resolve_instrument_context("NVDA") == "CONTEXTO NVDA"     # sem licao: oficial
    g.licao_bloco = "LICAO"
    assert g.resolve_instrument_context("NVDA") == "CONTEXTO NVDA\n\nLICAO"

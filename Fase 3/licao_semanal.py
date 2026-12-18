"""
LICAO SEMANAL - a autoavaliacao que os proprios agentes escrevem no sabado (pasta
TCC\\Semanal, revisao_semanal.py) volta para o prompt da semana seguinte.

Este arquivo e IGUAL nas Fases 1, 2 e 3 (cada fase tem a sua copia). Ele so LE o arquivo
memoria\\licao_semanal.md da propria fase e monta o bloco de texto que entra no prompt.
Sem rede, sem modelo.

Formato do arquivo (escrito pela revisao do sabado):
    SEMANA: 2026-10-26 a 2026-10-30
    VALIDA_DESDE: 2026-11-02
    IDIOMA: en
    ---
    - licao 1
    - licao 2

Regras:
  - sem arquivo (ou arquivo vazio/ilegivel) -> nenhuma licao: o prompt fica igual ao de
    antes desta funcao existir;
  - a licao so vale para analises com data (Nova York) a partir de VALIDA_DESDE (a
    segunda-feira seguinte a revisao). A decisao da noite de sexta, usada na manha de
    segunda, continua sendo a que foi feita SEM a licao nova;
  - o texto e um codigo (sha) da licao ficam gravados em cada analise.
"""
import hashlib
from pathlib import Path

ARQUIVO = Path("memoria") / "licao_semanal.md"
VERSAO_BLOCO = "LS-v1"
LIMITE_CARACTERES = 2500        # protecao: um arquivo enorme nunca entra no prompt inteiro

_CABECALHO = {
    "en": (
        "WEEKLY SELF-REVIEW OF THIS TEAM (week {semana}). On Saturday the same model reviewed "
        "this team's own real results of that week (decisions, orders, profits and losses) "
        "and wrote the lessons below for the next analyses. They describe this team's own "
        "process over a small sample (one week), so they are not orders and not proven "
        "rules: weigh them against today's evidence (and the academic framework, when there "
        "is one) and say so when a lesson does not apply today."
    ),
    "pt": (
        "AUTOAVALIAÇÃO SEMANAL DA SUA PRÓPRIA CARTEIRA (semana {semana}). No sábado, o mesmo "
        "modelo revisou os seus resultados reais dessa semana (decisões, ordens, lucros e "
        "prejuízos) e escreveu as lições abaixo para as próximas análises. Elas descrevem o "
        "seu próprio processo numa amostra pequena (uma semana): não são ordens nem regras "
        "comprovadas. Pese-as contra os dados de hoje e diga quando uma lição não se aplicar."
    ),
}


def ler_arquivo(caminho):
    """-> {"semana", "valida_desde", "idioma", "texto"} ou None (sem arquivo / ilegivel)."""
    caminho = Path(caminho)
    try:
        bruto = caminho.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    bruto = bruto.replace("\r\n", "\n")
    if "\n---\n" not in bruto:
        return None
    cabeca, corpo = bruto.split("\n---\n", 1)
    campos = {}
    for linha in cabeca.split("\n"):
        if ":" in linha:
            chave, valor = linha.split(":", 1)
            campos[chave.strip().upper()] = valor.strip()
    texto = corpo.strip()[:LIMITE_CARACTERES].strip()
    if not texto or not campos.get("SEMANA") or not campos.get("VALIDA_DESDE"):
        return None
    return {"semana": campos["SEMANA"], "valida_desde": campos["VALIDA_DESDE"],
            "idioma": (campos.get("IDIOMA") or "en").lower(), "texto": texto}


def carregar(pasta, data_analise):
    """
    A licao que vale para uma analise feita em `data_analise` ('AAAA-MM-DD', Nova York).
    -> {"semana", "valida_desde", "idioma", "texto", "sha", "versao_bloco"} ou None.
    """
    licao = ler_arquivo(Path(pasta) / ARQUIVO)
    if licao is None or str(data_analise) < licao["valida_desde"]:
        return None
    licao["sha"] = hashlib.sha256(
        f"{licao['semana']}|{licao['texto']}".encode("utf-8")).hexdigest()[:12]
    licao["versao_bloco"] = VERSAO_BLOCO
    return licao


def bloco(licao):
    """Texto que entra no prompt ('' se nao houver licao)."""
    if not licao:
        return ""
    idioma = licao.get("idioma") if licao.get("idioma") in _CABECALHO else "en"
    return f"{_CABECALHO[idioma].format(semana=licao['semana'])}\n{licao['texto']}"


def registro(licao):
    """O que fica gravado no JSON de auditoria de cada analise."""
    if not licao:
        return None
    return {k: licao.get(k) for k in ("semana", "valida_desde", "idioma", "sha", "versao_bloco",
                                      "texto")}


def classe_com_licao(TradingAgentsGraph):
    """
    (Fase 2) Subclasse do grafo oficial que acrescenta a licao ao texto de contexto que o
    codigo oficial entrega aos 12 agentes (o mesmo caminho que a Fase 3 usa para a ficha).
    Sem licao (atributo licao_bloco vazio), o grafo e exatamente o oficial.
    """
    class GrafoComLicao(TradingAgentsGraph):
        licao_bloco = ""

        def resolve_instrument_context(self, ticker, asset_type="stock", trade_date=None):
            base = super().resolve_instrument_context(ticker, asset_type, trade_date)
            extra = getattr(self, "licao_bloco", "") or ""
            return f"{base}\n\n{extra}" if extra else base

    return GrafoComLicao

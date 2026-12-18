"""
FASE 1 - o que fica gravado em disco: o CSV de decisoes (dado bruto do TCC) e o
arquivo de auditoria (JSON) de cada rodada. Sem rede, sem Alpaca, sem modelo.

O CSV tem as MESMAS colunas da Fase 2, na mesma ordem (as 15 originais da Fase 1 + as
da Fase 2), mais 4 colunas proprias da Fase 1 no fim. Assim os logs das fases podem ser
juntados numa planilha so.

Na Fase 1 o modelo analisa as 7 acoes JUNTAS, numa chamada so; por isso o JSON de
auditoria e um por RODADA (rodada_<data>_<run>.json), e nao um por acao.
O JSON tambem serve de "cache do dia": rodando de novo no mesmo dia, o programa
reaproveita a analise ja feita (nao gasta Gemini). Use --refazer para analisar de novo.
"""
import csv
import json
import os
from datetime import date, timedelta
from pathlib import Path

SCHEMA = 11         # Fase 1 v1.1 (a Fase 2 usa 2 e a Fase 3 usa 3/4)

CAMPOS_LOG = [
    # as 15 colunas originais da Fase 1 (mesmos nomes e mesma ordem)
    "run_id", "timestamp", "symbol", "model", "action", "confidence",
    "ref_price", "stop_loss", "take_profit", "qty_ordered", "reasoning",
    "analysis", "qty_before", "order_status", "order_id",
    # as extras da Fase 2 (mesmos nomes; as que nao se aplicam a Fase 1 ficam vazias)
    "condition", "provider", "mode", "analysis_date", "rating", "trader_action",
    "time_horizon", "risk_reward", "stop_source", "target_source",
    "open_orders_before", "analysis_reused", "llm_calls", "tokens_in", "tokens_out",
    "minutes", "account_number", "tradingagents_version", "audit_file",
    # etapas noite/manha (mesmas da Fase 2)
    "stage", "morning_check", "check_reason", "night_rating",
    # proprias da Fase 1
    "prompt_version", "prompt_sha", "days_held", "premarket_change",
]


def gravar_log(caminho, linha):
    """
    Acrescenta uma linha ao CSV. Se o arquivo existir com colunas diferentes,
    ele e renomeado para ..._versao_antiga.csv (mesmo mecanismo das outras fases).
    UTF-8 com BOM so ao criar, para o Excel abrir com acentos certos.
    """
    caminho = str(caminho)
    if os.path.isfile(caminho):
        with open(caminho, newline="", encoding="utf-8-sig") as f:
            primeira = f.readline().strip()
        if primeira != ",".join(CAMPOS_LOG):
            base = caminho[:-4] if caminho.endswith(".csv") else caminho
            antigo, n = f"{base}_versao_antiga.csv", 1
            while os.path.exists(antigo):
                n += 1
                antigo = f"{base}_versao_antiga{n}.csv"
            os.rename(caminho, antigo)
            print(f"(Log antigo guardado como: {antigo})")

    existe = os.path.isfile(caminho)
    with open(caminho, "a", newline="",
              encoding="utf-8" if existe else "utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS_LOG)
        if not existe:
            escritor.writeheader()
        escritor.writerow(linha)


def salvar_json(caminho, pacote):
    """Grava o JSON de auditoria de forma segura (escreve num temporario e troca)."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(pacote, ensure_ascii=False, indent=2, default=str),
                          encoding="utf-8")
    os.replace(temporario, caminho)


def _pacote_ok(pacote, ativos=None):
    ok = (isinstance(pacote, dict) and pacote.get("schema") == SCHEMA
          and pacote.get("status_analise") == "ok"
          and isinstance(pacote.get("resumo"), dict)
          and isinstance(pacote["resumo"].get("decisoes"), dict)
          and isinstance(pacote.get("ativos"), list))
    if ok and ativos:
        ok = set(ativos) <= set(pacote["ativos"])
    return ok


def _ler(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def buscar_rodada_salva(pasta_resultados, data, etapas=None, ativos=None):
    """
    A rodada MAIS RECENTE e completa desta data (e, se `etapas` for dado, so das etapas
    listadas: "noite", "manha" ou "unica") que cobre as `ativos`.
    Devolve (caminho, pacote) ou (None, None).
    """
    pasta = Path(pasta_resultados)
    if not pasta.is_dir():
        return None, None
    for caminho in sorted(pasta.glob(f"rodada_{data}_*.json"), reverse=True):
        pacote = _ler(caminho)
        if _pacote_ok(pacote, ativos) and pacote.get("data_analise") == data and (
                etapas is None or pacote.get("etapa", "unica") in etapas):
            return caminho, pacote
    return None, None


def buscar_rodada_noite(pasta_resultados, antes_de, dia_esperado=None, max_dias=5,
                        ativos=None):
    """
    A rodada da NOITE (ou unica) mais recente com data ANTERIOR a `antes_de`.
    Se `dia_esperado` for dado (o pregao anterior), so serve se for desse dia ou de
    depois (rodada de domingo); senao,
    serve se tiver no maximo `max_dias` de idade. Devolve (caminho, pacote) ou (None, None).
    """
    pasta = Path(pasta_resultados)
    if not pasta.is_dir():
        return None, None
    limite = (date.fromisoformat(antes_de) - timedelta(days=max_dias)).isoformat()
    melhores = []
    for caminho in pasta.glob("rodada_*.json"):
        pacote = _ler(caminho)
        if not _pacote_ok(pacote, ativos) or pacote.get("etapa", "unica") not in ("noite", "unica"):
            continue
        dia = str(pacote.get("data_analise") or "")
        if not (limite <= dia < antes_de):
            continue
        melhores.append((dia, caminho.name, caminho, pacote))
    if not melhores:
        return None, None
    dia, _, caminho, pacote = max(melhores)
    if dia_esperado and dia < dia_esperado:   # mais nova serve (domingo)
        return None, None
    return caminho, pacote

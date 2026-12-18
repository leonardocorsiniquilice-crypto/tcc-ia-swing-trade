"""
FASE 3 - o que fica gravado em disco: o CSV de decisoes (dado bruto do TCC) e o
arquivo de auditoria (JSON) de cada analise. Sem rede, sem Alpaca, sem modelo.

O JSON de auditoria tambem serve de "cache do dia": se o programa for rodado de
novo no mesmo dia, ele reaproveita a analise ja feita (nao gasta chamadas do
Gemini e nao muda a decisao no meio do dia). Use --refazer para analisar de novo.
"""
import csv
import json
import os
import re
from pathlib import Path

SCHEMA = 4          # Fase 3 v3.0.1 (a Fase 2 usa 2: analises de uma fase nunca servem a outra;
                    # 3 = Fase 3 v3.0, cujo painel nao tinha a data do resultado)

CAMPOS_LOG = [
    # as 15 colunas da Fase 1 (mesmos nomes e mesma ordem)
    "run_id", "timestamp", "symbol", "model", "action", "confidence",
    "ref_price", "stop_loss", "take_profit", "qty_ordered", "reasoning",
    "analysis", "qty_before", "order_status", "order_id",
    # extras da Fase 2 (mesmas colunas)
    "condition", "provider", "mode", "analysis_date", "rating", "trader_action",
    "time_horizon", "risk_reward", "stop_source", "target_source",
    "open_orders_before", "analysis_reused", "llm_calls", "tokens_in", "tokens_out",
    "minutes", "account_number", "tradingagents_version", "audit_file",
    # etapas noite/manha
    "stage", "morning_check", "check_reason", "night_rating",
    # camada academica (Fase 3)
    "academic_version", "academic_sha", "theme_tags",
    "momentum_12_1", "ret5", "move5_z", "vol20", "regime_spy", "regime_stock", "vix",
    "risk5_var95", "days_held", "earnings_bdays", "panel_errors",
    "trader_sim_stop_prob", "trader_sim_var95",
    "final_sim_stop_prob", "final_sim_target_prob", "final_sim_var95", "final_sim_mean",
]


def secao_do_gestor(texto, rotulo):
    """Texto de '**<rotulo>**: ...' ate o proximo rotulo (numa linha so), ou ''."""
    if not texto:
        return ""
    achado = re.search(
        rf"\*\*{re.escape(rotulo)}\*\*:\s*(.+?)(?=\n\s*\*\*[^*\n]+\*\*:|\Z)",
        texto, re.DOTALL)
    return " ".join(achado.group(1).split()) if achado else ""


def gravar_log(caminho, linha):
    """
    Acrescenta uma linha ao CSV. Se o arquivo existir com colunas diferentes,
    ele e renomeado para ..._versao_antiga.csv (mesmo mecanismo da Fase 1).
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


def _pacote_ok(pacote, ativo):
    return (isinstance(pacote, dict) and pacote.get("schema") == SCHEMA
            and pacote.get("status_analise") == "ok" and pacote.get("ativo") == ativo
            and isinstance(pacote.get("resumo"), dict)
            and isinstance(pacote.get("relatorios"), dict))


def _ler(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def buscar_analise_salva(pasta_resultados, ativo, data, etapas=None):
    """
    Acha a analise MAIS RECENTE e completa desta acao nesta data (e, se `etapas` for
    dado, so das etapas listadas: "noite", "manha" ou "unica").
    Devolve (caminho, pacote) ou (None, None).
    """
    pasta = Path(pasta_resultados)
    if not pasta.is_dir():
        return None, None
    for caminho in sorted(pasta.glob(f"{ativo}_{data}_*.json"), reverse=True):
        pacote = _ler(caminho)
        if _pacote_ok(pacote, ativo) and pacote.get("data_analise") == data and (
                etapas is None or pacote.get("etapa", "unica") in etapas):
            return caminho, pacote
    return None, None


def buscar_analise_noite(pasta_resultados, ativo, antes_de, dia_esperado=None, max_dias=5):
    """
    A analise da NOITE (ou de uma rodada unica) mais recente com data ANTERIOR a `antes_de`.
    Se `dia_esperado` for dado (o pregao anterior), so serve se for desse dia ou de
    depois (rodada de domingo); senao, serve
    se tiver no maximo `max_dias` de idade. Devolve (caminho, pacote) ou (None, None).
    """
    from datetime import date, timedelta
    pasta = Path(pasta_resultados)
    if not pasta.is_dir():
        return None, None
    limite = (date.fromisoformat(antes_de) - timedelta(days=max_dias)).isoformat()
    melhores = []
    for caminho in pasta.glob(f"{ativo}_*.json"):
        pacote = _ler(caminho)
        if not _pacote_ok(pacote, ativo) or pacote.get("etapa", "unica") not in ("noite", "unica"):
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

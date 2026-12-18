"""
Gera um grafico de candles do ativo com ICONES nos pontos onde o robo
comprou e vendeu:

    triangulo verde para cima  = COMPRA
    triangulo vermelho para baixo = VENDA (inclui saidas automaticas por
                                    alvo ou por stop)

Os pontos vem das ordens realmente executadas na Alpaca (a fonte oficial),
nao do arquivo de log. Se existir uma posicao aberta, o grafico tambem
desenha linhas horizontais com o preco de entrada, o stop e o alvo.

Como usar:
    python grafico.py              -> um grafico para cada uma das 7 acoes
    python grafico.py NVDA         -> so uma acao (ou varias: NVDA,TSLA)
    python grafico.py NVDA 120     -> e quantos dias para tras mostrar

Os graficos sao salvos na pasta "graficos" (dentro da pasta do projeto) e a
pasta e aberta automaticamente no Windows.
"""
import os
import sys
import csv

import matplotlib
matplotlib.use("Agg")  # desenha direto em arquivo PNG, sem abrir janela
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from dotenv import load_dotenv

from alpaca_client import AlpacaClient

load_dotenv()

# v1.1: le o log oficial da Fase 1 (o .env antigo podia ter LOG_PATH=decisions_log.csv)
LOG_PATH = "decisions_log_fase1.csv"
DEFAULT_SYMBOLS = "AAPL,MSFT,GOOGL,AMZN,NVDA,META,TSLA"  # as 7 Magnificas

GREEN = "#1a9850"
RED = "#d73027"
GREY = "#555555"


def _enum_text(value) -> str:
    """Transforma um enum da Alpaca (ou texto) em texto minusculo simples."""
    return str(getattr(value, "value", value)).lower()


def last_levels_from_log(symbol: str) -> dict:
    """Pega o stop e o alvo da compra mais recente enviada para esse ativo."""
    if not os.path.isfile(LOG_PATH):
        return {}
    with open(LOG_PATH, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for row in reversed(rows):
        if (row.get("symbol") == symbol and row.get("action") == "BUY"
                and row.get("order_status") == "ENVIADA"
                and row.get("stop_loss") and row.get("take_profit")):
            return {"stop": float(row["stop_loss"]),
                    "target": float(row["take_profit"])}
    return {}


def draw_chart(bars_df, orders, symbol: str, out_path: str, levels=None):
    """
    Desenha o grafico e salva em `out_path`.

    bars_df : DataFrame com indice de datas (UTC) e colunas open/high/low/close
    orders  : lista de ordens executadas (objetos da Alpaca)
    levels  : dict opcional com "entry", "stop" e "target" (precos) da posicao aberta
    """
    # Datas dos candles no horario de Nova York, sem hora (1 candle = 1 dia)
    dates = bars_df.index.tz_convert("America/New_York").tz_localize(None).normalize()
    n = len(bars_df)

    fig, ax = plt.subplots(figsize=(13, 6.5))

    # --- candles ---------------------------------------------------------
    for i, (_, row) in enumerate(bars_df.iterrows()):
        color = GREEN if row["close"] >= row["open"] else RED
        ax.vlines(i, row["low"], row["high"], color=color, linewidth=1)
        body_low = min(row["open"], row["close"])
        body_h = max(abs(row["close"] - row["open"]), 1e-6)
        ax.bar(i, body_h, bottom=body_low, width=0.6, color=color, zorder=2)

    # --- icones das ordens executadas ------------------------------------
    plotted = 0
    for order in orders:
        fill_day = (pd.Timestamp(order.filled_at).tz_convert("America/New_York")
                    .tz_localize(None).normalize())
        pos = dates.get_indexer([fill_day], method="pad")[0]
        if pos < 0:
            continue  # ordem anterior ao periodo mostrado

        price = float(order.filled_avg_price)
        side = _enum_text(order.side)
        order_type = _enum_text(getattr(order, "order_type", None)
                                or getattr(order, "type", None))

        if side == "buy":
            marker, color, label, offset = "^", GREEN, "COMPRA", (0, -34)
        else:
            if order_type == "limit":
                label = "ALVO"
            elif order_type.startswith("stop"):
                label = "STOP"
            else:
                label = "VENDA"
            marker, color, offset = "v", RED, (0, 28)

        ax.scatter(pos, price, marker=marker, s=220, color=color,
                   edgecolor="black", linewidth=1.2, zorder=5)
        ax.annotate(f"{label}\nUS$ {price:.2f}", (pos, price),
                    textcoords="offset points", xytext=offset, ha="center",
                    fontsize=8.5, fontweight="bold", color=color, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.25", fc="white",
                              ec=color, lw=0.8))
        plotted += 1

    # --- linhas da posicao aberta ---------------------------------------
    legend_items = [
        Line2D([0], [0], marker="^", color="w", markerfacecolor=GREEN,
               markeredgecolor="black", markersize=11, label="Compra"),
        Line2D([0], [0], marker="v", color="w", markerfacecolor=RED,
               markeredgecolor="black", markersize=11,
               label="Venda / alvo / stop"),
    ]
    if levels:
        for key, text, color, style in (
            ("entry", "Entrada", GREY, "-"),
            ("target", "Alvo", GREEN, "--"),
            ("stop", "Stop", RED, "--"),
        ):
            value = levels.get(key)
            if value:
                ax.axhline(value, color=color, linestyle=style, linewidth=1.2,
                           alpha=0.8, zorder=1)
                ax.annotate(f"{text} {value:.2f}", (n + 4.5, value),
                            textcoords="offset points", xytext=(0, 3),
                            ha="right", va="bottom", fontsize=8.5,
                            color=color, fontweight="bold", zorder=6,
                            bbox=dict(boxstyle="round,pad=0.15", fc="white",
                                      ec="none", alpha=0.85))
                legend_items.append(Line2D([0], [0], color=color,
                                           linestyle=style, label=f"{text} (posicao aberta)"))

    # --- acabamento -------------------------------------------------------
    step = max(1, n // 10)
    ticks = list(range(0, n, step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([dates[i].strftime("%d/%m") for i in ticks])
    ax.set_xlim(-1, n + 5)
    ax.set_ylabel("Preco (US$)")
    ax.set_title(f"{symbol} - compras e vendas do agente (conta paper trading)",
                 fontsize=13, fontweight="bold")
    ax.grid(alpha=0.25, zorder=0)
    ax.legend(handles=legend_items, loc="upper left", fontsize=9)

    if plotted == 0:
        ax.text(0.5, 0.5, "Nenhuma ordem executada neste periodo ainda",
                transform=ax.transAxes, ha="center", va="center",
                fontsize=12, color=GREY, alpha=0.7)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return plotted


def generate_charts(alpaca, symbols, days: int, out_dir: str) -> list:
    """Gera um grafico PNG por ativo dentro de `out_dir`. Devolve os caminhos."""
    bars_by_symbol = alpaca.get_recent_bars_many(symbols, lookback_days=days)
    all_orders = alpaca.get_filled_orders(symbols)
    positions = alpaca.get_positions_info()

    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for symbol in symbols:
        bars_df = bars_by_symbol.get(symbol)
        if bars_df is None or bars_df.empty:
            print(f"{symbol}: sem dados de preco, pulei.")
            continue

        orders = [o for o in all_orders if o.symbol == symbol]
        levels = None
        if symbol in positions:
            levels = {"entry": positions[symbol]["avg_entry_price"],
                      **last_levels_from_log(symbol)}

        out_path = os.path.join(out_dir, f"grafico_{symbol}.png")
        plotted = draw_chart(bars_df, orders, symbol, out_path, levels)
        print(f"{symbol}: grafico salvo ({plotted} ordem(ns) desenhada(s)).")
        paths.append(out_path)
    return paths


def main():
    symbols = [s.strip().upper() for s in
               os.getenv("TRADE_SYMBOLS", DEFAULT_SYMBOLS).split(",") if s.strip()]
    days = 90
    for arg in sys.argv[1:]:
        if arg.isdigit():
            days = int(arg)
        else:
            symbols = [s.strip().upper() for s in arg.split(",") if s.strip()]

    out_dir = "graficos"
    paths = generate_charts(AlpacaClient(), symbols, days, out_dir)
    if not paths:
        print("Nenhum grafico foi gerado.")
        return

    print(f"\nGraficos salvos na pasta: {os.path.abspath(out_dir)}")
    if hasattr(os, "startfile"):  # Windows: abre a pasta (ou a imagem unica)
        os.startfile(paths[0] if len(paths) == 1 else out_dir)


if __name__ == "__main__":
    main()

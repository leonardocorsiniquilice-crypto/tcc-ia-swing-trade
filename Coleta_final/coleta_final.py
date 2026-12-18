"""
TCC - COLETA FINAL (19/11/2026).  SO LEITURA: nenhuma ordem e enviada, nada e cancelado
e nenhum arquivo das fases e alterado. Rode com  COLETA_FINAL.bat  (a qualquer hora).
PERIODO DO TCC: 30/10 a 18/11/2026. Tudo e avaliado no FECHAMENTO DE 18/11 (DATA_CORTE).

PASSO 1 - LEITURA DAS 3 CONTAS PAPER DA ALPACA (chaves do .env de cada fase):
  conta, posicoes, todas as ordens (com as pernas de stop e alvo), execucoes, historico do
  patrimonio (diario e por hora), precos diarios das 7 acoes + SPY + QQQ e o calendario.
  "ENCERRAMENTO NO CORTE": as posicoes abertas no fim de 18/11 (refeitas a partir das
  execucoes) sao avaliadas como se fossem vendidas no fechamento desse dia. E so uma conta:
  as posicoes CONTINUAM abertas e o experimento segue igual.
  Este passo so faz pedidos de LEITURA (HTTP GET): nao existe neste arquivo nenhum
  comando que envie, altere ou cancele ordens.

PASSO 2 - REVISOES SEMANAIS EM ENSAIO (02-06/11, 09-13/11 e 16-18/11): o mesmo programa
  da revisao de sabado (Semanal\\revisao_semanal.py, RS-v1), com o mesmo modelo, em modo
  ENSAIO (nenhuma licao e gravada; as fases continuam com a licao atual). Cada semana usa
  a licao que estava valendo NELA e, nas semanas ja encerradas, as posicoes do fim daquela
  semana. 9 chamadas ao Gemini (1 por fase por semana). Durante este passo a biblioteca da
  Alpaca fica TRAVADA em modo leitura (qualquer pedido que nao seja leitura e bloqueado).

Saida:  Coleta_final\\saida\\<data_hora>\\   (e uma copia em  saida\\ultima\\ ).
Opcoes:  --so-conta  (so o passo 1)   --so-revisoes  (so o passo 2)
         --refazer   (refaz as revisoes de hoje)   --sem-perguntar  (nao pergunta nada)
         --ate AAAA-MM-DD  (outra data de corte)
Nunca mostra nem grava as chaves.
"""
import csv
import json
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PASTA = Path(__file__).resolve().parent
PASTA_TCC = PASTA.parent
VERSAO = "CF-2 (19/11/2026, corte em 18/11)"
FASES = [("1", "Fase 1", "fase1"), ("2", "Fase 2", "fase2"), ("3", "Fase 3", "fase3")]
SIMBOLOS = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA"]
REFERENCIAS = ["SPY", "QQQ"]
INICIO_DADOS = date(2026, 10, 20)        # antes da primeira ordem do experimento
INICIO_HISTORICO = date(2026, 10, 26)    # primeira semana do experimento
SEMANAS_ENSAIO = [date(2026, 11, 2), date(2026, 11, 9), date(2026, 11, 16)]
DATA_CORTE = date(2026, 11, 18)          # fim do periodo do TCC: fechamento de 18/11/2026
URL_CORRETORA = "https://paper-api.alpaca.markets"     # SEMPRE a conta PAPER (simulacao)
URL_DADOS = "https://data.alpaca.markets"
ESPERAS = (3, 8, 20)
STATUS_FINAIS = ("filled", "canceled", "expired", "rejected", "replaced", "done_for_day")
CHAVES_ID = ("ALPACA_API_KEY", "APCA_API_KEY_ID", "ALPACA_KEY_ID", "ALPACA_KEY")
CHAVES_SEGREDO = ("ALPACA_SECRET_KEY", "APCA_API_SECRET_KEY", "ALPACA_SECRET")

try:
    from zoneinfo import ZoneInfo
    NOVA_YORK = ZoneInfo("America/New_York")
except Exception:  # noqa: BLE001  (Windows sem tzdata)
    import pytz
    NOVA_YORK = pytz.timezone("America/New_York")

for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass


def hora_ny(dia, hora, minuto):
    """datetime de Nova York (funciona com zoneinfo ou pytz)."""
    if hasattr(NOVA_YORK, "localize"):
        return NOVA_YORK.localize(datetime(dia.year, dia.month, dia.day, hora, minuto))
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=NOVA_YORK)


# ===================================================================== registro
class Registro:
    """Escreve na tela e em registro.txt (nunca levanta excecao)."""

    def __init__(self, arquivo=None):
        self.arquivo = arquivo
        self.linhas = []
        self.resumo = []

    def destaque(self, texto=""):
        """Linha que tambem vai para o RESUMO.txt."""
        self.resumo.append(texto)
        self(texto)

    def __call__(self, texto=""):
        linha = f"{datetime.now():%d/%m/%Y %H:%M:%S}  {texto}"
        self.linhas.append(linha)
        try:
            print(linha, flush=True)
        except Exception:  # noqa: BLE001
            pass
        if self.arquivo:
            try:
                with open(self.arquivo, "a", encoding="utf-8") as f:
                    f.write(linha + "\n")
            except OSError:
                pass


# ========================================================================= .env
def ler_env(arquivo):
    """Le KEY=valor do .env da fase sem mexer nas variaveis do programa."""
    valores = {}
    try:
        texto = Path(arquivo).read_text(encoding="utf-8-sig")
    except OSError:
        return valores
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        if linha.lower().startswith("export "):
            linha = linha[7:].strip()
        chave, valor = linha.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        elif " #" in valor:
            valor = valor.split(" #", 1)[0].strip()
        valores[chave.strip()] = valor
    return valores


def chaves_alpaca(env):
    chave = next((env[k] for k in CHAVES_ID if env.get(k)), "")
    segredo = next((env[k] for k in CHAVES_SEGREDO if env.get(k)), "")
    return chave, segredo


# ================================================================ HTTP: SO GET
def _http_get(url, params, cabecalhos, tempo):
    """Unico acesso a rede deste passo: um pedido HTTP GET. -> (status, texto)."""
    try:
        import requests
    except ImportError:
        requests = None
    if requests is not None:
        resposta = requests.get(url, params=params, headers=cabecalhos, timeout=tempo)
        return resposta.status_code, resposta.text
    import urllib.error
    import urllib.parse
    import urllib.request
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    pedido = urllib.request.Request(url, headers=cabecalhos, method="GET")
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as resposta:
            return resposta.status, resposta.read().decode("utf-8")
    except urllib.error.HTTPError as erro:
        return erro.code, erro.read().decode("utf-8", "replace")


class ErroLeitura(Exception):
    def __init__(self, texto, status=None):
        super().__init__(texto)
        self.status = status


class LeitorAlpaca:
    """Leituras da Alpaca (conta PAPER) por HTTP GET. Nao ha metodo que envie nada."""

    def __init__(self, chave, segredo, http=None, esperas=ESPERAS):
        self._cabecalhos = {"APCA-API-KEY-ID": chave, "APCA-API-SECRET-KEY": segredo,
                            "Accept": "application/json"}
        self._segredos = [s for s in (chave, segredo) if s]
        self._http = http or _http_get
        self._esperas = esperas
        self.pedidos = 0

    def _limpar(self, texto):
        for segredo in self._segredos:
            texto = texto.replace(segredo, "***")
        return texto

    def ler(self, base, caminho, params=None):
        url = base + caminho
        for n in range(len(self._esperas) + 1):
            ultimo = n == len(self._esperas)
            self.pedidos += 1
            try:
                status, texto = self._http(url, dict(params or {}), dict(self._cabecalhos), 60)
            except Exception as erro:  # noqa: BLE001  (rede)
                if ultimo:
                    raise ErroLeitura(self._limpar(f"{type(erro).__name__}: {str(erro)[:200]}"))
                time.sleep(self._esperas[n])
                continue
            if status == 200:
                return json.loads(texto) if texto else None
            if status in (429, 500, 502, 503, 504) and not ultimo:
                time.sleep(self._esperas[n])
                continue
            raise ErroLeitura(self._limpar(f"HTTP {status} em {caminho}: {str(texto)[:200]}"),
                              status)

    # ------------------------------------------------------------ corretora
    def conta(self):
        return self.ler(URL_CORRETORA, "/v2/account")

    def relogio(self):
        return self.ler(URL_CORRETORA, "/v2/clock")

    def calendario(self, inicio, fim):
        return self.ler(URL_CORRETORA, "/v2/calendar",
                        {"start": inicio.isoformat(), "end": fim.isoformat()})

    def posicoes(self):
        return self.ler(URL_CORRETORA, "/v2/positions") or []

    def ordens(self, desde):
        """Todas as ordens (qualquer status) desde `desde`, com as pernas (nested)."""
        params = {"status": "all", "limit": 500, "nested": "true", "direction": "asc",
                  "after": f"{desde.isoformat()}T00:00:00Z"}
        todas, vistas = [], set()
        for _ in range(50):
            lote = self.ler(URL_CORRETORA, "/v2/orders", params) or []
            novas = [o for o in lote if o.get("id") not in vistas]
            for o in novas:
                vistas.add(o.get("id"))
            todas.extend(novas)
            if len(lote) < 500 or not novas:
                break
            params["after"] = lote[-1].get("submitted_at") or lote[-1].get("created_at")
        return todas

    def atividades(self, desde):
        """Todas as atividades da conta (execucoes, dividendos...) desde `desde`."""
        params = {"after": f"{desde.isoformat()}T00:00:00Z", "direction": "asc",
                  "page_size": 100}
        todas, vistas = [], set()
        for _ in range(100):
            lote = self.ler(URL_CORRETORA, "/v2/account/activities", params) or []
            novas = [a for a in lote if a.get("id") not in vistas]
            for a in novas:
                vistas.add(a.get("id"))
            todas.extend(novas)
            if len(lote) < 100 or not novas:
                break
            params["page_token"] = lote[-1].get("id")
        return todas

    def historico(self, timeframe, inicio, fim_utc):
        params = {"timeframe": timeframe, "start": f"{inicio.isoformat()}T00:00:00-05:00",
                  "end": fim_utc.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if timeframe != "1D":
            params["intraday_reporting"] = "market_hours"
            params["pnl_reset"] = "no_reset"
        try:
            return self.ler(URL_CORRETORA, "/v2/account/portfolio/history", params)
        except ErroLeitura:
            # forma mais simples (a mesma da revisao semanal): ultimo mes
            reserva = {"timeframe": timeframe, "period": "1M"}
            if timeframe != "1D":
                reserva["intraday_reporting"] = "market_hours"
            return self.ler(URL_CORRETORA, "/v2/account/portfolio/history", reserva)

    # ----------------------------------------------------------------- dados
    def barras(self, simbolos, timeframe, inicio_utc, fim_utc, feed, ajuste="raw"):
        params = {"symbols": ",".join(simbolos), "timeframe": timeframe,
                  "start": inicio_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "end": fim_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "feed": feed, "adjustment": ajuste, "limit": 10000}
        saida = {}
        for _ in range(50):
            resposta = self.ler(URL_DADOS, "/v2/stocks/bars", params) or {}
            for simbolo, lista in (resposta.get("bars") or {}).items():
                saida.setdefault(simbolo, []).extend(lista or [])
            token = resposta.get("next_page_token")
            if not token:
                break
            params["page_token"] = token
        return saida

    def ultimos_negocios(self, simbolos, feed="iex"):
        resposta = self.ler(URL_DADOS, "/v2/stocks/trades/latest",
                            {"symbols": ",".join(simbolos), "feed": feed}) or {}
        return resposta.get("trades") or {}


# ============================================================ calculos (puros)
def _num(valor):
    try:
        if valor in (None, ""):
            return None
        return float(valor)
    except (TypeError, ValueError):
        return None


def _momento(texto):
    if not texto:
        return None
    momento = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


def dia_ny(texto_ou_momento):
    m = _momento(texto_ou_momento) if isinstance(texto_ou_momento, str) else texto_ou_momento
    return m.astimezone(NOVA_YORK).date() if m else None


def serie_historico(historico):
    """Historico da Alpaca -> [(date NY, patrimonio)] (pula pontos vazios)."""
    pontos = []
    if not historico:
        return pontos
    for ts, eq in zip(historico.get("timestamp") or [], historico.get("equity") or []):
        if eq is None:
            continue
        momento = datetime.fromtimestamp(int(ts), tz=timezone.utc)
        pontos.append((momento.astimezone(NOVA_YORK).date(), float(eq)))
    return pontos


def achatar_ordens(ordens):
    """Ordens com pernas -> linhas planas (uma por ordem ou perna)."""
    linhas = []

    def guardar(o, pai=""):
        linhas.append({
            "id": o.get("id"), "pai": pai, "simbolo": o.get("symbol"),
            "lado": o.get("side"), "tipo": o.get("type") or o.get("order_type"),
            "classe": o.get("order_class"), "status": o.get("status"),
            "qty": o.get("qty"), "qty_executada": o.get("filled_qty"),
            "preco_medio_execucao": o.get("filled_avg_price"),
            "preco_limite": o.get("limit_price"), "preco_stop": o.get("stop_price"),
            "validade": o.get("time_in_force"), "criada_em": o.get("created_at"),
            "enviada_em": o.get("submitted_at"), "executada_em": o.get("filled_at"),
            "cancelada_em": o.get("canceled_at"), "expirada_em": o.get("expired_at"),
            "falhou_em": o.get("failed_at"), "client_order_id": o.get("client_order_id")})
        for perna in o.get("legs") or []:
            guardar(perna, o.get("id"))

    for ordem in ordens:
        guardar(ordem)
    return linhas


def contagem_status(linhas):
    contagem = {}
    for linha in linhas:
        if linha["pai"]:
            continue
        chave = str(linha["status"])
        contagem[chave] = contagem.get(chave, 0) + 1
    return dict(sorted(contagem.items()))


def ultima_compra_por_ativo(ordens_planas):
    """{simbolo: date NY da ultima compra executada}."""
    saida = {}
    for o in ordens_planas:
        if o["lado"] == "buy" and o["executada_em"]:
            dia = dia_ny(o["executada_em"])
            if o["simbolo"] not in saida or dia > saida[o["simbolo"]]:
                saida[o["simbolo"]] = dia
    return saida


def posicoes_fifo(execucoes, fim):
    """
    execucoes = [(momento, simbolo, lado, qty, preco)]. Refaz as posicoes no FIM do dia `fim`
    (Nova York) por lotes FIFO. -> {simbolo: (qty, preco_medio)}
    """
    lotes = {}
    for momento, simbolo, lado, qty, preco in sorted(execucoes, key=lambda x: x[0]):
        if momento.astimezone(NOVA_YORK).date() > fim:
            continue
        fila = lotes.setdefault(simbolo, [])
        if lado == "buy":
            fila.append([qty, preco])
            continue
        resta = qty
        while resta > 1e-9 and fila:
            usado = min(resta, fila[0][0])
            fila[0][0] -= usado
            resta -= usado
            if fila[0][0] <= 1e-9:
                fila.pop(0)
    saida = {}
    for simbolo, fila in lotes.items():
        qty = sum(q for q, _ in fila)
        if qty > 1e-9:
            saida[simbolo] = (qty, sum(q * p for q, p in fila) / qty)
    return saida


def execucoes_das_ordens(ordens_planas):
    """Ordens planas (Alpaca) -> [(momento, simbolo, lado, qty, preco)] das executadas."""
    saida = []
    for o in ordens_planas:
        qty, preco = _num(o.get("qty_executada")), _num(o.get("preco_medio_execucao"))
        if o.get("executada_em") and qty and preco:
            saida.append((_momento(o["executada_em"]), o["simbolo"], str(o["lado"]), qty, preco))
    return saida


def fechamentos_diarios(mercado):
    """{simbolo: {date: fechamento}} com o melhor feed disponivel (SIP consolidado ou IEX)."""
    for chave in ("diario_sip_raw", "diario_iex_raw"):
        barras = mercado.get(chave)
        if barras:
            return chave, {s: {dia_ny(b["t"]): float(b["c"]) for b in lista if b.get("t")}
                           for s, lista in barras.items()}
    return None, {}


def encerramento_no_corte(d, fechamentos, corte):
    """
    Cada posicao aberta no fim de `corte`, avaliada como se fosse vendida no fechamento
    desse dia. So uma conta: nada e enviado e as posicoes continuam abertas.
    """
    ordens = d.get("ordens_planas") or []
    abertas = posicoes_fifo(execucoes_das_ordens(ordens), corte)
    compras = {}
    for o in ordens:
        if str(o["lado"]) == "buy" and o.get("executada_em"):
            dia = dia_ny(o["executada_em"])
            if dia <= corte and dia > compras.get(o["simbolo"], date(1900, 1, 1)):
                compras[o["simbolo"]] = dia
    linhas, valor_total, resultado_total = [], 0.0, 0.0
    for simbolo, (qty, medio) in sorted(abertas.items()):
        dias = {k: v for k, v in fechamentos.get(simbolo, {}).items() if k and k <= corte}
        preco = dias[max(dias)] if dias else None
        valor = qty * preco if preco is not None else None
        resultado = (preco - medio) * qty if preco is not None else None
        if valor is not None:
            valor_total += valor
            resultado_total += resultado
        linhas.append({
            "simbolo": simbolo, "qty": qty, "preco_medio": medio,
            "preco_encerramento": preco,
            "dia_do_preco": max(dias).isoformat() if dias else None,
            "valor_encerramento": valor, "custo": qty * medio, "resultado": resultado,
            "resultado_pct": (preco / medio - 1) if (preco and medio) else None,
            "ultima_compra": compras[simbolo].isoformat() if simbolo in compras else None})
    serie = serie_historico(d.get("historico_diario"))
    no_corte = [v for dia, v in sorted(serie) if dia <= corte]
    patrimonio = no_corte[-1] if no_corte else None
    pendentes = [o for o in ordens if not o["pai"] and o.get("enviada_em")
                 and dia_ny(o["enviada_em"]) <= corte
                 and (not o.get("executada_em") or dia_ny(o["executada_em"]) > corte)
                 and not (o.get("cancelada_em") and dia_ny(o["cancelada_em"]) <= corte)
                 and not (o.get("expirada_em") and dia_ny(o["expirada_em"]) <= corte)]
    return {"data_corte": corte.isoformat(), "posicoes": linhas, "valor_posicoes": valor_total,
            "resultado_aberto": resultado_total, "patrimonio_no_corte": patrimonio,
            "caixa_no_corte": (patrimonio - valor_total) if patrimonio is not None else None,
            "compras_pendentes_no_corte": len(pendentes)}


def retorno_desde(serie, dia_base, valor_final):
    """Retorno de `valor_final` contra o patrimonio do fechamento de `dia_base` (ou antes)."""
    antes = [v for d, v in sorted(serie) if d <= dia_base]
    if not antes or not antes[-1] or valor_final is None:
        return None, None
    return antes[-1], valor_final / antes[-1] - 1


# ======================================================== passo 1: as contas
def _dolar(v):
    return "n/d" if v is None else f"US$ {v:,.2f}"


def _pct(v):
    return "n/d" if v is None else f"{v * 100:+.2f}%"


def _gravar_json(caminho, dados):
    Path(caminho).write_text(json.dumps(dados, ensure_ascii=False, indent=2, default=str),
                             encoding="utf-8")


def _gravar_csv(caminho, linhas, colunas=None):
    colunas = colunas or (list(linhas[0].keys()) if linhas else ["vazio"])
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=colunas, extrasaction="ignore")
        escritor.writeheader()
        for linha in linhas:
            escritor.writerow(linha)


def coletar_fase(leitor, nome, conta_esperada, agora_utc):
    """Tudo de uma fase (dados brutos). Nunca levanta excecao: os erros vao em 'erros'."""
    d = {"fase": nome, "erros": [], "lido_em_utc": agora_utc.isoformat()}
    try:
        d["conta"] = leitor.conta()
    except ErroLeitura as erro:
        d["erros"].append(f"conta: {erro}")
        return d
    numero = str(d["conta"].get("account_number", ""))
    d["numero_conta"] = numero
    if conta_esperada and numero != conta_esperada:
        d["erros"].append(f"as chaves sao da conta {numero}, mas o .env espera {conta_esperada}: "
                          "fase IGNORADA")
        d.pop("conta")
        return d
    tarefas = [
        ("posicoes", lambda: leitor.posicoes()),
        ("ordens", lambda: leitor.ordens(INICIO_DADOS)),
        ("atividades", lambda: leitor.atividades(INICIO_DADOS)),
        ("historico_diario", lambda: leitor.historico("1D", INICIO_HISTORICO, agora_utc)),
        ("historico_hora", lambda: leitor.historico("1H", INICIO_HISTORICO, agora_utc)),
    ]
    for chave, tarefa in tarefas:
        try:
            d[chave] = tarefa()
        except ErroLeitura as erro:
            d["erros"].append(f"{chave}: {erro}")
            d[chave] = [] if chave in ("posicoes", "ordens", "atividades") else None
    d["ordens_planas"] = achatar_ordens(d.get("ordens") or [])
    d["status_ordens"] = contagem_status(d["ordens_planas"])
    serie = serie_historico(d.get("historico_diario"))
    d["patrimonio_diario"] = [(dia.isoformat(), v) for dia, v in serie]
    return d


def completar_fase(d, fechamentos, corte):
    if "conta" not in d:
        return
    e = encerramento_no_corte(d, fechamentos, corte)
    d["encerramento_no_corte"] = e
    serie = serie_historico(d.get("historico_diario"))
    valor = e["patrimonio_no_corte"]
    d["base_29_10"], d["retorno_desde_29_10"] = retorno_desde(serie, date(2026, 10, 29), valor)
    d["retorno_desde_inicio"] = (valor / 100000.0 - 1) if valor else None
    if valor is None:
        d["erros"].append(f"sem patrimonio de {corte:%d/%m} no historico da Alpaca")


def resumo_fase(d, corte):
    l = [f"{d['fase'].upper()} - conta {d.get('numero_conta', '?')}"]
    if "conta" not in d:
        l.append("   NAO LIDA: " + "; ".join(d["erros"]))
        return l
    c, e = d["conta"], d["encerramento_no_corte"]
    l.append(f"   ENCERRAMENTO NO FECHAMENTO DE {corte:%d/%m/%Y} (as posicoes continuam abertas):")
    if e["posicoes"]:
        for p in e["posicoes"]:
            l.append(f"     {p['simbolo']:<5} {p['qty']:g} x {_dolar(p['preco_encerramento'])} "
                     f"(medio {_dolar(p['preco_medio'])}) = {_dolar(p['valor_encerramento'])} | "
                     f"resultado {_dolar(p['resultado'])} ({_pct(p['resultado_pct'])})")
    else:
        l.append("     nenhuma posicao aberta nesse fechamento")
    l.append(f"   Patrimonio no fechamento de {corte:%d/%m}: {_dolar(e['patrimonio_no_corte'])}"
             f" | desde o fechamento de 29/10 ({_dolar(d.get('base_29_10'))}): "
             f"{_pct(d.get('retorno_desde_29_10'))} | desde o inicio (US$ 100.000,00): "
             f"{_pct(d.get('retorno_desde_inicio'))}")
    l.append(f"   Agora, na Alpaca: patrimonio {_dolar(_num(c.get('equity')))} | caixa "
             f"{_dolar(_num(c.get('cash')))} | status {c.get('status')}")
    l.append(f"   Ordens desde {INICIO_DADOS:%d/%m}: " + (", ".join(
        f"{k} {v}" for k, v in d["status_ordens"].items()) or "nenhuma"))
    if d["erros"]:
        l.append("   AVISOS: " + "; ".join(d["erros"]))
    return l


def passo1_contas(pasta_tcc, saida, registro, http=None, agora_utc=None, corte=None):
    """Le as 3 contas e o mercado. -> codigo (0 ok, 1 com avisos, 2 nada lido)."""
    agora_utc = agora_utc or datetime.now(timezone.utc)
    corte = corte or DATA_CORTE
    registro(f"PASSO 1 - leitura das contas paper da Alpaca (so leitura); corte em {corte:%d/%m/%Y}")
    resultados, leitor_mercado, numeros = {}, None, {}
    calendario = None
    for chave, nome, slug in FASES:
        env = ler_env(pasta_tcc / nome / ".env")
        id_chave, segredo = chaves_alpaca(env)
        if not id_chave or not segredo:
            registro(f"{nome}: sem chaves da Alpaca no .env -> pulada")
            resultados[slug] = {"fase": nome, "erros": ["sem chaves da Alpaca no .env"]}
            continue
        leitor = LeitorAlpaca(id_chave, segredo, http=http)
        if calendario is None:
            try:
                calendario = leitor.calendario(INICIO_HISTORICO, date(2026, 12, 31))
            except ErroLeitura as erro:
                registro(f"   aviso: calendario indisponivel ({erro})")
                calendario = []
        registro(f"{nome}: lendo a conta...")
        d = coletar_fase(leitor, nome, env.get("ALPACA_CONTA_ESPERADA", "").strip(), agora_utc)
        resultados[slug] = d
        if "conta" in d:
            numeros.setdefault(d["numero_conta"], []).append(nome)
            leitor_mercado = leitor_mercado or leitor
    repetidas = {n: f for n, f in numeros.items() if len(f) > 1}

    mercado = {"lido_em_utc": agora_utc.isoformat(), "data_corte": corte.isoformat(),
               "calendario": calendario or [], "erros": []}
    if leitor_mercado is not None:
        registro("Precos do mercado (7 acoes + SPY + QQQ)...")
        todos = SIMBOLOS + REFERENCIAS
        inicio = datetime(2026, 10, 1, tzinfo=timezone.utc)
        for feed, fim in (("sip", agora_utc - timedelta(minutes=16)), ("iex", agora_utc)):
            for ajuste in ("raw", "all"):
                try:
                    mercado[f"diario_{feed}_{ajuste}"] = leitor_mercado.barras(
                        todos, "1Day", inicio, fim, feed, ajuste)
                except ErroLeitura as erro:
                    mercado["erros"].append(f"diario {feed}/{ajuste}: {erro}")
        try:
            mercado["relogio"] = leitor_mercado.relogio()
        except ErroLeitura as erro:
            mercado["erros"].append(f"relogio: {erro}")
        if mercado["erros"]:
            registro("   avisos do mercado (sem efeito se o outro feed respondeu): "
                     + "; ".join(mercado["erros"]))
    feed, fechamentos = fechamentos_diarios(mercado)
    mercado["feed_dos_fechamentos"] = feed
    mercado["fechamentos_no_corte"] = {
        s: v.get(corte) for s, v in fechamentos.items()}
    _gravar_json(saida / "mercado.json", mercado)

    for chave, nome, slug in FASES:
        d = resultados[slug]
        completar_fase(d, fechamentos, corte)
        for linha in resumo_fase(d, corte):
            registro.destaque(linha)
        registro.destaque("")
        _gravar_json(saida / f"conta_{slug}.json", d)
        if d.get("ordens_planas") is not None:
            _gravar_csv(saida / f"ordens_{slug}.csv", d.get("ordens_planas") or [])
            _gravar_csv(saida / f"execucoes_{slug}.csv",
                        [a for a in d.get("atividades") or [] if a.get("activity_type") == "FILL"],
                        ["id", "activity_type", "transaction_time", "type", "symbol", "side",
                         "qty", "price", "cum_qty", "leaves_qty", "order_id", "order_status"])
            outras = [a for a in d.get("atividades") or [] if a.get("activity_type") != "FILL"]
            if outras:
                _gravar_json(saida / f"outras_atividades_{slug}.json", outras)
    if repetidas:
        registro.destaque("ATENCAO: a mesma conta aparece em mais de uma fase: "
                          + "; ".join(f"{n} ({', '.join(f)})" for n, f in repetidas.items()))
    if feed:
        registro.destaque(f"Fechamentos usados: feed {feed.split('_')[1].upper()} da Alpaca.")

    # tabelas que juntam as 3 fases
    linhas = []
    for slug, d in resultados.items():
        for p in (d.get("encerramento_no_corte") or {}).get("posicoes", []):
            linhas.append({"fase": d["fase"], **p})
    _gravar_csv(saida / "encerramento_no_corte.csv", linhas,
                ["fase", "simbolo", "qty", "preco_medio", "preco_encerramento", "dia_do_preco",
                 "valor_encerramento", "custo", "resultado", "resultado_pct", "ultima_compra"])
    dias = sorted({dia for d in resultados.values() for dia, _ in d.get("patrimonio_diario") or []})
    tabela = []
    for dia in dias:
        linha = {"dia": dia}
        for slug, d in resultados.items():
            linha[slug] = dict(d.get("patrimonio_diario") or []).get(dia)
        tabela.append(linha)
    _gravar_csv(saida / "patrimonio_diario.csv", tabela, ["dia", "fase1", "fase2", "fase3"])
    totais = [{"fase": d["fase"], "conta": d.get("numero_conta"),
               "data_corte": corte.isoformat(),
               "patrimonio_no_corte": (d.get("encerramento_no_corte") or {}).get(
                   "patrimonio_no_corte"),
               "posicoes_abertas_no_corte": len((d.get("encerramento_no_corte") or {}).get(
                   "posicoes", [])),
               "resultado_aberto_no_corte": (d.get("encerramento_no_corte") or {}).get(
                   "resultado_aberto"),
               "base_29_10": d.get("base_29_10"),
               "retorno_desde_29_10": d.get("retorno_desde_29_10"),
               "retorno_desde_inicio": d.get("retorno_desde_inicio"),
               "patrimonio_agora": _num((d.get("conta") or {}).get("equity")),
               "erros": " | ".join(d.get("erros") or [])} for d in resultados.values()]
    _gravar_csv(saida / "encerramento_totais.csv", totais)
    lidas = sum(1 for d in resultados.values() if "conta" in d)
    if lidas == 0:
        return 2
    return 0 if lidas == 3 and not any(d.get("erros") for d in resultados.values()) else 1


# ================================================= passo 2: revisoes em ensaio
def instalar_trava_alpaca():
    """Bloqueia na biblioteca alpaca-py qualquer pedido que nao seja LEITURA (GET)."""
    try:
        from alpaca.common.rest import RESTClient
    except Exception:  # noqa: BLE001
        return False
    for nome in ("_request", "_one_request"):
        original = getattr(RESTClient, nome, None)
        if original is None or getattr(original, "_trava_leitura", False):
            continue

        def so_leitura(self, method, *args, _original=original, **kwargs):
            if str(method).upper() != "GET":
                raise RuntimeError(f"BLOQUEADO pela coleta final (so leitura): {method}")
            return _original(self, method, *args, **kwargs)

        so_leitura._trava_leitura = True
        setattr(RESTClient, nome, so_leitura)
    return True


def licao_vigente(pasta_tcc, segunda, slug):
    """
    Licao que estava no prompt da fase na semana que comeca em `segunda`: a gravada pela
    ultima revisao OFICIAL da semana anterior (Semanal\\historico\\<segunda-7>_<fase>.json).
    -> (texto no formato do licao_semanal.md ou None, origem)
    """
    anterior = segunda - timedelta(days=7)
    arquivo = pasta_tcc / "Semanal" / "historico" / f"{anterior.isoformat()}_{slug}.json"
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        revisao = (dados.get("dados") or {}).get("revisao")
        if revisao is not None and dados.get("modo", "").startswith("OFICIAL"):
            licoes = [str(x).strip() for x in revisao.get("licoes") or [] if str(x).strip()]
            return ("\n".join(f"- {x}" for x in licoes) or None), arquivo.name
    except (OSError, ValueError):
        pass
    copia = pasta_tcc / "Semanal" / "historico" / f"licao_anterior_{slug}_{segunda.isoformat()}.md"
    try:
        texto = copia.read_text(encoding="utf-8-sig")
        if f"SEMANA: {anterior.isoformat()}" in texto and "\n---\n" in texto:
            return texto.split("\n---\n", 1)[1].strip() or None, copia.name
    except OSError:
        pass
    return None, "nenhuma licao encontrada"


def posicoes_na_data(ordens, fechamentos, fim):
    """
    Posicoes no fim do dia `fim`, refeitas a partir das ordens executadas (formato da revisao
    semanal), avaliadas pelo fechamento desse dia. Mesmo formato de FonteAlpaca.posicoes().
    """
    execucoes = [(_momento(o["quando"]), o["simbolo"], o["lado"], float(o["qty"]),
                  float(o["preco"]))
                 for o in ordens if o.get("quando") and o.get("preco") and o.get("qty")]
    saida = []
    for simbolo, (qty, medio) in sorted(posicoes_fifo(execucoes, fim).items()):
        pontos = [v for d, v in sorted(fechamentos.get(simbolo, [])) if d <= fim]
        atual = pontos[-1] if pontos else None
        saida.append({"simbolo": simbolo, "qty": qty, "preco_medio": medio,
                      "preco_atual": atual,
                      "lucro": (atual - medio) * qty if atual is not None else None,
                      "lucro_pct": (atual / medio - 1) if atual is not None else None})
    return saida


class FonteNaData:
    """Fonte da revisao semanal com as POSICOES do fim da semana pedida (nao as de hoje)."""

    def __init__(self, base, fim, hoje):
        self.base, self.fim, self.hoje = base, fim, hoje

    def conta(self):
        return self.base.conta()

    def historico(self):
        return self.base.historico()

    def ordens(self, desde):
        return self.base.ordens(desde)

    def fechamentos(self, simbolos, inicio, fim):
        return self.base.fechamentos(simbolos, inicio, fim)

    def posicoes(self):
        if self.fim >= self.hoje:
            return self.base.posicoes()
        ordens = self.base.ordens(self.fim - timedelta(days=60))
        simbolos = sorted({o["simbolo"] for o in ordens if o.get("simbolo")})
        fechamentos = self.base.fechamentos(simbolos, self.fim - timedelta(days=10),
                                            self.fim) if simbolos else {}
        return posicoes_na_data(ordens, fechamentos, self.fim)


def _ensaio_ok(pasta_tcc, segunda, slug, hoje_local, licao, fim):
    arquivo = pasta_tcc / "Semanal" / "historico" / f"{segunda.isoformat()}_{slug}_ensaio.json"
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    d = dados.get("dados") or {}
    return (str(dados.get("gerado_em", ""))[:10] == hoje_local.isoformat()
            and list(dados.get("semana") or [])[-1:] == [fim.isoformat()]
            and d.get("revisao") is not None and not d.get("erros")
            and (d.get("licao_anterior") or None) == licao)


def passo2_revisoes(pasta_tcc, saida, registro, hoje_ny=None, refazer=False,
                    criar_fonte_base=None, criar_ia=None, modulo=None, corte=None):
    """Refaz as revisoes semanais em ENSAIO ate o `corte`. -> codigo (0 ok, 1 alguma falhou)."""
    corte = corte or DATA_CORTE
    registro(f"PASSO 2 - revisoes semanais em ENSAIO ate {corte:%d/%m/%Y} (nenhuma licao e "
             "gravada)")
    if modulo is None:
        sys.path.insert(0, str(pasta_tcc / "Semanal"))
        import revisao_semanal as modulo  # noqa: PLC0415
    rs = modulo
    if instalar_trava_alpaca():
        registro("   biblioteca da Alpaca travada em modo leitura durante este passo")
    hoje_ny = hoje_ny or rs.agora_ny().date()
    hoje_local = datetime.now().date()
    criar_fonte_base = criar_fonte_base or (
        lambda env: rs.FonteAlpaca(env["ALPACA_API_KEY"], env["ALPACA_SECRET_KEY"]))
    original_licao = rs.licao_anterior
    destino = saida / "revisoes_ensaio"
    destino.mkdir(parents=True, exist_ok=True)
    manifesto, codigo = [], 0
    try:
        ate = min(corte, hoje_ny)
        for segunda in SEMANAS_ENSAIO:
            if segunda > ate:
                continue
            fim = rs.semana_alvo(ate, segunda)[2]
            licoes = {chave: licao_vigente(pasta_tcc, segunda, slug) for chave, _, slug in FASES}
            por_pasta = {nome: licoes[chave][0] for chave, nome, _ in FASES}
            if not refazer and all(_ensaio_ok(pasta_tcc, segunda, slug, hoje_local,
                                              licoes[chave][0], fim) for chave, _, slug in FASES):
                registro(f"Semana de {segunda:%d/%m}: ensaio de hoje ja existe e esta completo "
                         "-> mantido (use --refazer para refazer)")
                resultado = 0
            else:
                registro(f"Semana de {segunda:%d/%m} a {fim:%d/%m}: licao vigente de cada fase = "
                         + "; ".join(f"{nome}: {licoes[c][1]}" for c, nome, _ in FASES))
                rs.licao_anterior = lambda pasta_fase, _m=por_pasta: _m.get(Path(pasta_fase).name)
                argumentos = ["--ensaio", "--semana", segunda.isoformat()]
                log_semanal = pasta_tcc / "Agendamento" / "logs" / "semanal.txt"
                tamanho = log_semanal.stat().st_size if log_semanal.exists() else 0
                resultado = rs.main(argumentos, pasta_tcc=pasta_tcc,
                                    criar_fonte=lambda env, _f=fim: FonteNaData(
                                        criar_fonte_base(env), _f, hoje_ny),
                                    criar_ia=criar_ia, hoje=ate)
                rs.licao_anterior = original_licao
                try:
                    with open(log_semanal, "rb") as f:
                        f.seek(tamanho)
                        novas = f.read().decode("utf-8", "replace").splitlines()
                except OSError:
                    novas = []
                for linha in novas:
                    if "autoavaliacao" in linha or "faltou" in linha or "ERRO" in linha:
                        registro.destaque("   [revisao] " + linha[21:].strip())
                    else:
                        registro("   [revisao] " + linha[21:].strip())
            codigo = max(codigo, 1 if resultado else 0)
            copiados = []
            for _, _, slug in FASES:
                origem = pasta_tcc / "Semanal" / "historico" / f"{segunda.isoformat()}_{slug}_ensaio.json"
                if origem.exists():
                    shutil.copy2(origem, destino / origem.name)
                    copiados.append(origem.name)
            relatorio = pasta_tcc / "Relatorios" / f"relatorio_semana_{segunda.isoformat()}_ensaio.html"
            if relatorio.exists():
                shutil.copy2(relatorio, destino / relatorio.name)
                copiados.append(relatorio.name)
            manifesto.append({"semana": segunda.isoformat(), "fim": fim.isoformat(),
                              "codigo": resultado,
                              "licao_vigente": {nome: {"origem": licoes[c][1], "texto": licoes[c][0]}
                                                for c, nome, _ in FASES},
                              "arquivos": copiados})
    finally:
        rs.licao_anterior = original_licao
        _gravar_json(destino / "manifesto.json", {"versao": VERSAO, "gerado_em":
                                                  datetime.now().isoformat(),
                                                  "semanas": manifesto})
    return codigo


# ======================================================================== main
def ler_opcoes(argv):
    ops = {"conta": True, "revisoes": True, "refazer": False, "perguntar": True,
           "corte": DATA_CORTE}
    argv = list(argv)
    while "--ate" in argv:
        i = argv.index("--ate")
        if i + 1 >= len(argv):
            raise ValueError("--ate precisa de uma data AAAA-MM-DD")
        ops["corte"] = date.fromisoformat(argv[i + 1])
        del argv[i:i + 2]
    for a in argv:
        if a == "--so-conta":
            ops["revisoes"] = False
        elif a == "--so-revisoes":
            ops["conta"] = False
        elif a == "--refazer":
            ops["refazer"] = True
        elif a == "--sem-perguntar":
            ops["perguntar"] = False
        else:
            raise ValueError(f"opcao desconhecida: {a}")
    return ops


def antes_do_fechamento(agora_utc, corte):
    """True se o corte e HOJE e o pregao de hoje ainda nao terminou."""
    agora_ny = agora_utc.astimezone(NOVA_YORK)
    return (corte >= agora_ny.date() and agora_ny.weekday() < 5
            and (agora_ny.hour, agora_ny.minute) < (16, 10))


def main(argv=None, pasta_tcc=None, http=None, agora_utc=None, entrada=input):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        ops = ler_opcoes(argv)
    except ValueError as erro:
        print(f"ERRO: {erro}")
        return 2
    pasta_tcc = Path(pasta_tcc) if pasta_tcc else PASTA_TCC
    agora_utc = agora_utc or datetime.now(timezone.utc)
    if ops["perguntar"] and antes_do_fechamento(agora_utc, ops["corte"]):
        print("O pregao de Nova York ainda nao terminou (fecha as 18h00 de Brasilia).")
        print("Para o 'final do dia' ser o fechamento de verdade, rode depois das 18h10.")
        if entrada("Continuar mesmo assim? (S/N) ").strip().upper() not in ("S", "SIM"):
            print("Nada foi feito.")
            return 0
    saida = PASTA / "saida" / f"{datetime.now():%Y-%m-%d_%H%M}"
    if pasta_tcc != PASTA_TCC:
        saida = pasta_tcc / "Coleta_final" / "saida" / f"{datetime.now():%Y-%m-%d_%H%M%S}"
    saida.mkdir(parents=True, exist_ok=True)
    registro = Registro(saida / "registro.txt")
    registro(f"TCC - COLETA FINAL {VERSAO} - SO LEITURA (nenhuma ordem e enviada)")
    registro(f"Pasta do TCC: {pasta_tcc}")
    codigos = {}
    if ops["conta"]:
        try:
            codigos["conta"] = passo1_contas(pasta_tcc, saida, registro, http=http,
                                             agora_utc=agora_utc, corte=ops["corte"])
        except Exception as erro:  # noqa: BLE001
            registro(f"ERRO inesperado no passo 1: {type(erro).__name__}: {str(erro)[:300]}")
            codigos["conta"] = 3
    if ops["revisoes"]:
        try:
            codigos["revisoes"] = passo2_revisoes(pasta_tcc, saida, registro,
                                                  hoje_ny=agora_utc.astimezone(NOVA_YORK).date(),
                                                  refazer=ops["refazer"], corte=ops["corte"])
        except Exception as erro:  # noqa: BLE001
            registro(f"ERRO inesperado no passo 2: {type(erro).__name__}: {str(erro)[:300]}")
            codigos["revisoes"] = 3
    codigo = max(codigos.values()) if codigos else 0
    registro.destaque(f"Concluido (passo 1: {codigos.get('conta', 'pulado')} | passo 2: "
                      f"{codigos.get('revisoes', 'pulado')}; 0 = tudo certo). "
                      f"Arquivos em: {saida}")
    cabecalho = [f"TCC - COLETA FINAL {VERSAO} - lida em {datetime.now():%d/%m/%Y %H:%M} "
                 "(horario deste computador). SO LEITURA: nenhuma ordem foi enviada.", ""]
    (saida / "RESUMO.txt").write_text("\n".join(cabecalho + registro.resumo) + "\n",
                                      encoding="utf-8")
    ultima = saida.parent / "ultima"
    try:
        if ultima.exists():
            shutil.rmtree(ultima)
        shutil.copytree(saida, ultima)
    except OSError as erro:
        registro(f"aviso: nao consegui atualizar a copia 'ultima' ({erro})")
    registro("Pode avisar o Claude no chat que a coleta terminou.")
    return codigo


if __name__ == "__main__":
    sys.exit(main())

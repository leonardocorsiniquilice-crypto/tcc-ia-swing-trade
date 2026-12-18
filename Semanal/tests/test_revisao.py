"""
Testes da revisao semanal (revisao_semanal.py + relatorio_html.py), sem rede e sem chaves:
Alpaca e Gemini DE MENTIRA, numa pasta TCC temporaria.
"""
import importlib.util
import json
import shutil
import socket
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))
import revisao_semanal as rs  # noqa: E402

SEG = date(2026, 10, 26)
SABADO = date(2026, 10, 31)


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def bloquear(*a, **k):
        raise RuntimeError("teste tentou usar a rede")
    monkeypatch.setattr(socket.socket, "connect", bloquear)
    monkeypatch.setattr(socket, "create_connection", bloquear)


def _licao_semanal():
    """O leitor que as fases usam (copia identica em cada fase)."""
    for candidato in (PASTA.parent / "Fase 3" / "licao_semanal.py",
                      PASTA / "tests" / "licao_semanal.py"):
        if candidato.exists():
            spec = importlib.util.spec_from_file_location("licao_semanal_rs", candidato)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    pytest.skip("licao_semanal.py nao encontrado")


def _ts(dia, hora=14):
    return datetime(dia.year, dia.month, dia.day, hora, 30, tzinfo=timezone.utc).isoformat()


class FonteFalsa:
    def __init__(self, numero="PA-F", inicio=100000.0, fim=100150.0, ordens=None,
                 posicoes=None, falha=None):
        self.numero, self.inicio, self.fim = numero, inicio, fim
        self._ordens = ordens if ordens is not None else []
        self._posicoes = posicoes or []
        self.falha = falha or {}
        self.pedidos_ordens = []

    def _talvez_falhar(self, nome):
        if nome in self.falha:
            raise self.falha[nome]

    def conta(self):
        self._talvez_falhar("conta")
        return {"numero": self.numero, "patrimonio": self.fim, "caixa": 90000.0}

    def historico(self):
        self._talvez_falhar("historico")
        dias = [date(2026, 10, 23), date(2026, 10, 26), date(2026, 10, 27), date(2026, 10, 28),
                date(2026, 10, 29), date(2026, 10, 30)]
        passo = (self.fim - self.inicio) / 5
        return [(d, self.inicio + passo * i) for i, d in enumerate(dias)]

    def ordens(self, desde):
        self.pedidos_ordens.append(desde)
        self._talvez_falhar("ordens")
        return self._ordens

    def posicoes(self):
        return self._posicoes

    def fechamentos(self, simbolos, inicio, fim):
        dias = [date(2026, 10, 23), date(2026, 10, 30)]
        return {s: [(dias[0], 100.0), (dias[1], 101.0 if s == "SPY" else 98.0)]
                for s in simbolos}


def ordens_exemplo():
    return [
        # compra bracket da TSLA na quarta (stop executado na quinta; alvo cancelado)
        {"id": "b1", "pai": None, "simbolo": "TSLA", "lado": "buy", "tipo": "market",
         "classe": "bracket", "status": "filled", "qty": 2.0, "preco": 409.5,
         "quando": _ts(date(2026, 10, 28))},
        {"id": "b1s", "pai": "b1", "simbolo": "TSLA", "lado": "sell", "tipo": "stop",
         "classe": "bracket", "status": "filled", "qty": 2.0, "preco": 377.0,
         "quando": _ts(date(2026, 10, 29), 13)},
        {"id": "b1t", "pai": "b1", "simbolo": "TSLA", "lado": "sell", "tipo": "limit",
         "classe": "bracket", "status": "canceled", "qty": 0.0, "preco": None, "quando": None},
        # compra da semana anterior que saiu no alvo nesta semana
        {"id": "b2", "pai": None, "simbolo": "NVDA", "lado": "buy", "tipo": "market",
         "classe": "bracket", "status": "filled", "qty": 4.0, "preco": 200.0,
         "quando": _ts(date(2026, 10, 21))},
        {"id": "b2t", "pai": "b2", "simbolo": "NVDA", "lado": "sell", "tipo": "limit",
         "classe": "bracket", "status": "filled", "qty": 4.0, "preco": 212.0,
         "quando": _ts(date(2026, 10, 27))},
        # venda a mercado (nota de saida)
        {"id": "b3", "pai": None, "simbolo": "META", "lado": "buy", "tipo": "market",
         "classe": "bracket", "status": "filled", "qty": 1.0, "preco": 700.0,
         "quando": _ts(date(2026, 10, 20))},
        {"id": "v3", "pai": None, "simbolo": "META", "lado": "sell", "tipo": "market",
         "classe": "simple", "status": "filled", "qty": 1.0, "preco": 650.0,
         "quando": _ts(date(2026, 10, 30))},
    ]


# ------------------------------------------------------------------ calculos
def test_semana_alvo():
    assert rs.semana_alvo(SABADO) == (SEG, date(2026, 10, 30), date(2026, 10, 30),
                                      date(2026, 11, 2))
    assert rs.semana_alvo(date(2026, 11, 1))[0] == SEG                       # domingo
    seg, sex, fim, val = rs.semana_alvo(date(2026, 10, 28))                   # quarta (ensaio)
    assert (seg, fim) == (SEG, date(2026, 10, 28))
    assert rs.semana_alvo(SABADO, date(2026, 10, 19))[0] == date(2026, 10, 19)


def test_retorno_semana():
    pontos = [(date(2026, 10, 22), 90.0), (date(2026, 10, 23), 100.0),
              (date(2026, 10, 27), 105.0), (date(2026, 10, 30), 110.0)]
    ini, fim, pct = rs.retorno_semana(pontos, SEG, date(2026, 10, 30))
    assert (ini, fim) == (100.0, 110.0) and pct == pytest.approx(0.10)
    assert rs.retorno_semana(pontos[2:], SEG, date(2026, 10, 30))[2] is None


def test_operacoes_stop_alvo_e_venda():
    compras, saidas = rs.operacoes(ordens_exemplo(), SEG, date(2026, 10, 30))
    assert [c["simbolo"] for c in compras] == ["TSLA"]
    por = {s["simbolo"]: s for s in saidas}
    assert por["TSLA"]["motivo"] == "stop" and por["TSLA"]["resultado"] == pytest.approx(-65.0)
    assert por["NVDA"]["motivo"] == "alvo" and por["NVDA"]["resultado"] == pytest.approx(48.0)
    assert por["NVDA"]["entrada_dia"] == "2026-10-21"
    assert por["META"]["motivo"] == "venda (nota de saida)"
    assert por["META"]["resultado_pct"] == pytest.approx(650 / 700 - 1)


def test_reflexoes_oficiais(tmp_path):
    arq = tmp_path / "trading_memory.md"
    arq.write_text(
        "[2026-10-20 | NVDA | Buy | +4.1% | +2.0% | 5d | resolved:2026-10-27]\n\nDECISION:\n"
        "x\n\nREFLECTION:\nThe call worked.\n\n<!-- ENTRY_END -->\n\n"
        "[2026-10-28 | AAPL | Hold | pending]\n\nDECISION:\ny\n\n<!-- ENTRY_END -->\n\n"
        "[2026-10-10 | MSFT | Sell | -1% | -2% | 5d | resolved:2026-10-17]\n\nDECISION:\nz"
        "\n\n<!-- ENTRY_END -->\n\n", encoding="utf-8")
    r = rs.reflexoes_oficiais(arq, SEG, date(2026, 10, 30))
    assert len(r) == 1 and r[0]["simbolo"] == "NVDA" and r[0]["reflexao"] == "The call worked."


# ------------------------------------------------------------ pasta TCC falsa
CAB = ("run_id,timestamp,symbol,model,action,confidence,ref_price,stop_loss,take_profit,"
       "qty_ordered,reasoning,analysis,qty_before,order_status,order_id,condition,provider,"
       "mode,analysis_date,rating,llm_calls,stage,morning_check")


def montar_tcc(raiz):
    for n, nome in ((1, "Fase 1"), (2, "Fase 2"), (3, "Fase 3")):
        p = raiz / nome
        (p / "memoria").mkdir(parents=True)
        (p / ".env").write_text(f"ALPACA_API_KEY=PK{n}\nALPACA_SECRET_KEY=S{n}\n"
                                f"GOOGLE_API_KEY=G{n}\nALPACA_CONTA_ESPERADA=PA-F{n}\n",
                                encoding="utf-8")
        (p / f"decisions_log_fase{n}.csv").write_text(
            CAB + "\n"
            "r1,t,TSLA,m,BUY,,409,378.5,432,2,Momentum forte.,a,0,ENVIADA,o1,c,g,ENVIO,"
            "2026-10-28,Buy,25,MANHA,sem_fato_relevante\n"
            "r1,t,AAPL,m,HOLD,,344,,,0,Balanco proximo.,a,0,HOLD,,c,g,ENVIO,2026-10-28,Hold,"
            "1,MANHA,sem_fato_relevante\n"
            "r0,t,AAPL,m,HOLD,,344,,,0,Semana passada.,a,0,HOLD,,c,g,ENVIO,2026-10-21,Hold,"
            "9,MANHA,\n", encoding="utf-8")
        (p / f"decisions_log_fase{n}_noite.csv").write_text(
            CAB + "\nr9,t,TSLA,m,BUY,,409,378,432,0,x,a,0,NOITE_PLANEJADA,,c,g,NOITE,"
            "2026-10-27,Buy,150,NOITE,\n", encoding="utf-8")
    (raiz / "Agendamento" / "logs").mkdir(parents=True)
    (raiz / "Semanal").mkdir()
    shutil.copy(PASTA / "relatorio_html.py", raiz / "Semanal" / "relatorio_html.py")
    return raiz


class IAFalsa:
    def __init__(self, respostas):
        self.respostas = respostas          # {chave_api: Revisao | Exception}
        self.pedidos = []

    def __call__(self, chave, modelo):
        def chamar(sistema, usuario):
            self.pedidos.append((chave, modelo, sistema, usuario))
            r = self.respostas[chave]
            if isinstance(r, Exception):
                raise r
            return r, {"chamadas": 1, "tokens_entrada": 1000, "tokens_saida": 200}
        return chamar


def revisao(licoes, conf="baixa"):
    return rs.Revisao(resumo="Semana com uma saida pelo stop na TSLA.",
                      acertos=["Evitou AAPL antes do balanco."], erros=["Stop curto na TSLA."],
                      licoes_anteriores="", licoes=licoes, confianca=conf)


def fontes(**por_chave):
    padrao = {"PK1": FonteFalsa("PA-F1", ordens=ordens_exemplo()),
              "PK2": FonteFalsa("PA-F2", fim=99000.0),
              "PK3": FonteFalsa("PA-F3", fim=101000.0)}
    padrao.update(por_chave)
    return lambda env: padrao[env["ALPACA_API_KEY"]]


def test_revisao_oficial_grava_licoes_relatorio_e_historico(tmp_path):
    raiz = montar_tcc(tmp_path)
    antiga = raiz / "Fase 2" / "memoria" / "licao_semanal.md"
    antiga.write_text("SEMANA: x\nVALIDA_DESDE: 2026-10-26\nIDIOMA: en\n---\n- Old lesson.\n",
                      encoding="utf-8")
    ia = IAFalsa({"G1": revisao(["Licao um (TSLA bateu o stop).", "  "]),
                  "G2": revisao([]),                                # sem licao: a antiga sai
                  "G3": revisao(["- Lesson A [Theme D].", "Lesson B.", "c", "d", "e"])})
    codigo = rs.main([], pasta_tcc=raiz, criar_fonte=fontes(), criar_ia=ia, hoje=SABADO)
    assert codigo == 0
    ls = _licao_semanal()
    # Fase 1: licao em portugues, vale a partir de segunda 02/11
    l1 = ls.carregar(raiz / "Fase 1", "2026-11-02")
    assert l1["texto"] == "- Licao um (TSLA bateu o stop)." and l1["idioma"] == "pt"
    assert ls.carregar(raiz / "Fase 1", "2026-10-30") is None
    # Fase 2: sem licao -> a antiga sai (fica no historico)
    assert not antiga.exists()
    assert (raiz / "Semanal" / "historico" / "licao_anterior_fase2_2026-10-26.md").exists()
    # Fase 3: no maximo 4 licoes, sem o '-' duplicado
    l3 = ls.carregar(raiz / "Fase 3", "2026-11-02")
    assert l3["texto"].splitlines() == ["- Lesson A [Theme D].", "- Lesson B.", "- c", "- d"]
    # o pedido ao modelo traz os numeros e as regras
    pedido_f1 = [p for p in ia.pedidos if p[0] == "G1"][0]
    assert "Fase 1" in pedido_f1[2] and "separe RESULTADO de PROCESSO" in pedido_f1[2]
    assert "licoes em portugues do Brasil" in pedido_f1[2]
    assert "TSLA: comprada em 2026-10-28 a US$ 409.50, saiu em 2026-10-29 a US$ 377.00 " \
           "pelo motivo 'stop'" in pedido_f1[3]
    assert "S&P 500 (SPY) na semana: +1.00%" in pedido_f1[3]
    assert "2026-10-28 | TSLA | Buy | ENVIADA" in pedido_f1[3]
    assert "Semana passada" not in pedido_f1[3]                    # so a semana pedida
    pedido_f3 = [p for p in ia.pedidos if p[0] == "G3"][0]
    assert "licoes em ingles" in pedido_f3[2] and "ficha academica" in pedido_f3[2]
    assert "Old lesson" not in pedido_f3[3] and "primeira revisao" in pedido_f3[3]
    pedido_f2 = [p for p in ia.pedidos if p[0] == "G2"][0]
    assert "- Old lesson." in pedido_f2[3]                         # licao anterior avaliada
    # relatorio e historico
    html = (raiz / "Relatorios" / "relatorio_semana_2026-10-26.html").read_text(encoding="utf-8")
    for trecho in ("Relatório semanal do TCC", "Fase 1", "Fase 2", "Fase 3", "<svg",
                   "Licao um (TSLA bateu o stop).", "Lesson B.", "OFICIAL",
                   "Evitou AAPL antes do balanco.", "Stop curto na TSLA."):
        assert trecho in html, trecho
    hist = json.loads((raiz / "Semanal" / "historico" / "2026-10-26_fase1.json")
                      .read_text(encoding="utf-8"))
    d = hist["dados"]
    assert d["retorno"] == pytest.approx(0.0015) and d["chamadas_gemini"] == 26 + 150
    assert d["resultado_realizado"] == pytest.approx(-65 + 48 - 50)
    assert "PK1" not in json.dumps(hist) and "G1" not in json.dumps(hist)   # sem segredos
    log = (raiz / "Agendamento" / "logs" / "semanal.txt").read_text(encoding="utf-8")
    assert "REVISAO SEMANAL RS-v1 - OFICIAL" in log and "Concluido (codigo 0)" in log


def test_ensaio_nao_grava_licao(tmp_path):
    raiz = montar_tcc(tmp_path)
    ia = IAFalsa({"G1": revisao(["L1"]), "G2": revisao(["L2"]), "G3": revisao(["L3"])})
    assert rs.main(["--ensaio"], pasta_tcc=raiz, criar_fonte=fontes(), criar_ia=ia,
                   hoje=date(2026, 10, 29)) == 0
    assert not list(raiz.glob("Fase */memoria/licao_semanal.md"))
    assert (raiz / "Relatorios" / "relatorio_semana_2026-10-26_ensaio.html").exists()
    html = (raiz / "Relatorios" / "relatorio_semana_2026-10-26_ensaio.html").read_text(
        encoding="utf-8")
    assert "ensaio: lição NÃO gravada" in html


def test_falha_da_ia_mantem_a_licao_anterior(tmp_path):
    raiz = montar_tcc(tmp_path)
    antiga = raiz / "Fase 3" / "memoria" / "licao_semanal.md"
    antiga.write_text("SEMANA: x\nVALIDA_DESDE: 2026-10-26\nIDIOMA: en\n---\n- Keep me.\n",
                      encoding="utf-8")
    ia = IAFalsa({"G1": revisao(["L1"]), "G2": revisao(["L2"]),
                  "G3": TimeoutError("gemini fora")})
    assert rs.main([], pasta_tcc=raiz, criar_fonte=fontes(), criar_ia=ia, hoje=SABADO) == 1
    assert "- Keep me." in antiga.read_text(encoding="utf-8")
    html = (raiz / "Relatorios" / "relatorio_semana_2026-10-26.html").read_text(encoding="utf-8")
    assert "A autoavaliação não foi feita" in html and "TimeoutError" in html


def test_conta_errada_e_alpaca_fora_nao_derrubam(tmp_path):
    raiz = montar_tcc(tmp_path)
    ia = IAFalsa({"G1": revisao(["L1"]), "G2": revisao(["L2"]), "G3": revisao(["L3"])})
    criar = fontes(PK2=FonteFalsa("OUTRA-CONTA"),
                   PK3=FonteFalsa("PA-F3", falha={"historico": ConnectionError("x")}))
    assert rs.main([], pasta_tcc=raiz, criar_fonte=criar, criar_ia=ia, hoje=SABADO) == 0
    h2 = json.loads((raiz / "Semanal" / "historico" / "2026-10-26_fase2.json")
                    .read_text(encoding="utf-8"))["dados"]
    assert h2["retorno"] is None and "nao e a esperada" in h2["erros"][0]
    h3 = json.loads((raiz / "Semanal" / "historico" / "2026-10-26_fase3.json")
                    .read_text(encoding="utf-8"))["dados"]
    assert any("historico" in e for e in h3["erros"]) and h3["patrimonio_fim"] == 100150.0   # o da conta
    # mesmo sem numeros da Alpaca, a autoavaliacao sai (com o CSV) e avisa o que faltou
    pedido_f2 = [p for p in ia.pedidos if p[0] == "G2"][0][3]
    assert "DADOS QUE FALTARAM" in pedido_f2


def test_sem_ia_e_opcoes(tmp_path):
    raiz = montar_tcc(tmp_path)
    assert rs.main(["--sem-ia", "--fases", "1"], pasta_tcc=raiz, criar_fonte=fontes(),
                   criar_ia=None, hoje=SABADO) == 0
    assert not list(raiz.glob("Fase */memoria/licao_semanal.md"))
    assert rs.main(["--semana", "2026-10-27"], pasta_tcc=raiz) == 2          # nao e segunda
    assert rs.main(["--xyz"], pasta_tcc=raiz) == 2


# ------------------------------------------- objetos reais do SDK da Alpaca e do Gemini
def test_fonte_alpaca_le_os_objetos_reais_do_sdk():
    pytest.importorskip("alpaca")
    from alpaca.trading.models import Order, PortfolioHistory, Position, TradeAccount
    base_ordem = {
        "id": "61e69015-8549-4bfd-b9c3-01e75843f47d", "client_order_id": "c1",
        "created_at": "2026-10-28T13:00:00Z", "updated_at": "2026-10-29T13:31:00Z",
        "submitted_at": "2026-10-28T13:00:00Z", "asset_id": "b0b6dd9d-8b9b-48a9-ba46-b9d54906e415",
        "symbol": "TSLA", "asset_class": "us_equity", "qty": "2", "filled_qty": "2",
        "order_class": "bracket", "order_type": "market", "type": "market", "side": "buy",
        "time_in_force": "gtc", "status": "filled", "extended_hours": False,
        "filled_at": "2026-10-28T13:30:01.123456Z", "filled_avg_price": "409.515"}
    perna_stop = dict(base_ordem, id="71e69015-8549-4bfd-b9c3-01e75843f47d", side="sell",
                      order_type="stop", type="stop", stop_price="378.5",
                      filled_at="2026-10-29T13:31:00Z", filled_avg_price="377.0")
    perna_alvo = dict(base_ordem, id="81e69015-8549-4bfd-b9c3-01e75843f47d", side="sell",
                      order_type="limit", type="limit", limit_price="432", status="canceled",
                      filled_qty="0", filled_at=None, filled_avg_price=None)
    ordem = Order(**dict(base_ordem, legs=[perna_stop, perna_alvo]))
    hist = PortfolioHistory(timestamp=[1793073600, 1793160000], equity=[100000.0, 100150.0],
                            profit_loss=[0, 150.0], profit_loss_pct=[0, 0.0015],
                            base_value=100000.0, timeframe="1D")

    class Trading:
        def get_orders(self, filter=None):
            assert filter.nested is True
            return [ordem]

        def get_portfolio_history(self, history_filter=None):
            assert history_filter.timeframe == "1D"
            return hist

    f = object.__new__(rs.FonteAlpaca)
    f.trading = Trading()
    ordens = f.ordens(date(2026, 9, 1))
    assert [(o["lado"], o["tipo"], o["pai"] is not None) for o in ordens] == \
        [("buy", "market", False), ("sell", "stop", True), ("sell", "limit", True)]
    compras, saidas = rs.operacoes(ordens, SEG, date(2026, 10, 30))
    assert saidas[0]["motivo"] == "stop" and saidas[0]["resultado"] == pytest.approx(-65.03)
    pontos = f.historico()
    assert [d for d, _ in pontos] == [date(2026, 10, 27), date(2026, 10, 28)]


def test_chamador_do_gemini_le_a_resposta_estruturada(monkeypatch):
    genai = pytest.importorskip("google.genai")
    pedidos = []

    class Resposta:
        parsed = rs.Revisao(resumo="r", licoes=["a"], confianca="baixa")
        text = ""
        usage_metadata = None
        model_version = "gemini-teste"

    class Modelos:
        def generate_content(self, model, contents, config):
            pedidos.append((model, contents, config))
            return Resposta()

    class Cliente:
        def __init__(self, **k):
            self.models = Modelos()
    monkeypatch.setattr(genai, "Client", Cliente)
    rev, uso = rs.criar_chamador("chave", "gemini-3.5-flash-lite")("SISTEMA", "USUARIO")
    assert rev.licoes == ["a"] and uso["modelo_versao"] == "gemini-teste"
    modelo, conteudo, config = pedidos[0]
    assert modelo == "gemini-3.5-flash-lite" and conteudo == "USUARIO"
    assert config.system_instruction == "SISTEMA" and config.response_schema is rs.Revisao

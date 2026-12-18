"""
Teste offline do fluxo inteiro de executar_fase3.py (as 7 acoes), com Alpaca, agentes
e pergunta extra DE MENTIRA. Nao usa rede, chave de verdade, Alpaca nem modelo.
Roda numa copia dos arquivos dentro de uma pasta temporaria: nao mexe nos seus logs.
"""
import csv
import importlib.util
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("alpaca.trading")
pytest.importorskip("dotenv")
pytz = pytest.importorskip("pytz")
schemas = pytest.importorskip("tradingagents.agents.schemas")

ARQUIVOS = ["executar_fase3.py", "checagem.py", "comum.py", "corretora.py", "decisao.py", "medidor.py",
            "niveis.py", "ordens.py", "registro.py", "camada.py", "painel.py", "simulacao.py",
            "confirmacao.py", "licao_semanal.py", "noticias_alpaca.py",
            "materiais/ficha_academica.md"]
MODULOS = ["checagem", "comum", "corretora", "decisao", "medidor", "niveis", "ordens", "registro",
           "camada", "painel", "simulacao", "confirmacao", "licao_semanal", "noticias_alpaca",
           "executar_fase3_copia"]
SETE = ["AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA"]
PRECOS = {"AAPL": 200.0, "MSFT": 500.0, "GOOGL": 190.0, "AMZN": 220.0, "NVDA": 150.0,
          "META": 700.0, "TSLA": 400.0}
SEGREDO = "chave-google-falsa-so-para-teste-9f3k2m7q"


def _precos_teste():
    import pandas as pd
    return pd.DataFrame({"Date": pd.bdate_range("2025-01-02", periods=300),
                         "Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0})


PRECOS_TESTE = _precos_teste()


def _pasta_do_codigo():
    aqui = Path(__file__).resolve().parent
    for candidata in (aqui, aqui.parent):
        if (candidata / "executar_fase3.py").exists():
            return candidata
    pytest.skip("executar_fase3.py nao encontrado")


# ------------------------------------------------------------------- fakes
class CorretoraFalsa:
    def __init__(self, preco=None, caixa=100000.0, numero="PA-TESTE"):
        self.precos = dict(PRECOS if preco is None else preco)
        self.caixa, self.numero = caixa, numero
        self.posicoes_ = {}
        self.ordens = {}                 # simbolo -> lista de ordens abertas
        self.chamadas = []
        self.pregao = True
        self.anterior = None
        self.precos_agora = {}
        self.falha_em = {}               # {"comprar": {"MSFT": Exception}}
        self.numero_depois = None        # (n_chamadas_a_conta, novo_numero)
        self._n_conta = 0
        self.datas_compra = {}
        self.leituras_compra = []

    def conta(self):
        self._n_conta += 1
        numero = self.numero
        if self.numero_depois and self._n_conta > self.numero_depois[0]:
            numero = self.numero_depois[1]
        return {"numero": numero, "status": "ACTIVE", "caixa": self.caixa,
                "patrimonio": self.caixa, "bloqueada": False}

    def relogio(self):
        agora = datetime.now(timezone.utc)
        return {"aberto": False, "proxima_abertura": agora, "proximo_fechamento": agora}

    def dia_de_pregao(self, dia):
        return self.pregao

    def pregao_anterior(self, dia):
        return self.anterior

    def preco_recente(self, simbolo):
        preco = self.precos_agora.get(simbolo, self.precos.get(simbolo))
        return preco, datetime.now(timezone.utc)

    def posicoes(self):
        return self.posicoes_

    def ordens_abertas(self, simbolo):
        return list(self.ordens.get(simbolo, []))

    def ultimo_preco(self, simbolo):
        return self.precos.get(simbolo)

    def data_ultima_compra(self, simbolo):
        self.leituras_compra.append(simbolo)          # leitura: fica fora de self.chamadas
        return self.datas_compra.get(simbolo)

    def _falha(self, tipo, simbolo):
        erro = self.falha_em.get(tipo, {}).get(simbolo)
        if erro:
            raise erro

    def comprar(self, simbolo, qty, stop, alvo):
        self.chamadas.append(("comprar", simbolo, qty, stop, alvo))
        self._falha("comprar", simbolo)
        self.ordens.setdefault(simbolo, []).append({"id": "o-" + simbolo})
        return f"ordem-{simbolo}"

    def cancelar_ordens(self, simbolo):
        self.chamadas.append(("cancelar", simbolo))
        self._falha("cancelar", simbolo)
        return len(self.ordens.pop(simbolo, []))

    def vender(self, simbolo, qty):
        self.chamadas.append(("vender", simbolo, qty))
        self._falha("vender", simbolo)
        return f"venda-{simbolo}"


def estado(nota, acao_trader, stop=None, alvo=None):
    return {
        "trader_investment_plan": schemas.render_trader_proposal(schemas.TraderProposal(
            action=acao_trader, reasoning="r", stop_loss=stop)),
        "final_trade_decision": schemas.render_pm_decision(schemas.PortfolioDecision(
            rating=nota, executive_summary=f"Resumo do gestor ({nota}).",
            investment_thesis="Tese do gestor.", price_target=alvo, time_horizon="3-6 months")),
        "market_report": "relatorio tecnico", "sentiment_report": "s", "news_report": "n",
        "fundamentals_report": "f", "investment_plan": "i", "final_rating": nota,
        "investment_debate_state": {}, "risk_debate_state": {},
    }


def cenario(nota="Hold", stop=None, alvo=None, retorno=None, **extras):
    """O que os agentes de mentira respondem para uma acao."""
    acao = {"Buy": "Buy", "Overweight": "Buy", "Hold": "Hold"}.get(nota, "Sell")
    return {"estado": estado("Hold" if nota == "REVIEW" else nota, acao, stop, alvo),
            "nota": retorno or nota, **extras}


def resposta_llm():
    mensagem = SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 10})
    return SimpleNamespace(generations=[[SimpleNamespace(message=mensagem)]])


def cenarios_padrao():
    return {
        "AAPL": cenario("Buy", 184.0, 230.0),
        "MSFT": cenario("Overweight", None, 575.0),
        "GOOGL": cenario("Hold"),
        "AMZN": cenario("Buy"),
        "NVDA": cenario("Sell"),
        "META": cenario("Buy"),
        "TSLA": cenario("Hold", retorno="REVIEW"),
    }


def extras_padrao():
    from niveis import NiveisPropostos
    return {"MSFT": NiveisPropostos(stop_loss=460.0, price_target=999.0),
            "AMZN": NiveisPropostos(stop_loss=200.0, price_target=260.0),
            "META": None}


@pytest.fixture
def amb(tmp_path, monkeypatch):
    origem = _pasta_do_codigo()
    for nome in ARQUIVOS:
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(origem / nome, tmp_path / nome)
    for chave, valor in {
        "GOOGLE_API_KEY": SEGREDO, "ALPACA_API_KEY": "PKchavealpacafalsa",
        "ALPACA_SECRET_KEY": "segredoalpacafalso", "ALPACA_CONTA_ESPERADA": "PA-TESTE",
        "TRADINGAGENTS_RESULTS_DIR": str(tmp_path / "resultados"),
        "TRADINGAGENTS_CACHE_DIR": str(tmp_path / "cache"),
        "TRADINGAGENTS_MEMORY_LOG_PATH": str(tmp_path / "memoria" / "m.md"),
        "TRADINGAGENTS_NO_UPDATE_CHECK": "1",
        "ESPERA_TENTATIVA": "0", "PAUSA_ENTRE_ATIVOS": "15",
    }.items():
        monkeypatch.setenv(chave, valor)
    for nome in ("TRADE_SYMBOLS", "POSITION_SIZE_USD", "MODELO_GEMINI", "GEMINI_LIMITE_DIARIO",
                 "TENTATIVAS", "CONDICAO", "GEMINI_API_KEY",
                 "TRADINGAGENTS_OUTPUT_LANGUAGE", "ARREDONDAMENTO",
                 "GATILHO_VARIACAO"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.syspath_prepend(str(tmp_path))
    for nome in MODULOS:
        monkeypatch.delitem(sys.modules, nome, raising=False)

    spec = importlib.util.spec_from_file_location("executar_fase3_copia",
                                                  tmp_path / "executar_fase3.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    a = SimpleNamespace(
        camadas=[], blocos_por_analise=[], paineis=[], simulacoes=[], painel_falha=None,
        precos_carregados=[],
        modulo=modulo, pasta=tmp_path, corretora=CorretoraFalsa(),
        cenarios=cenarios_padrao(), extras=extras_padrao(), grafos=[], propagates=[],
        pedidos_extra=[], pausas=[], checagens={}, pedidos_checagem=[], noticias=[],
        confirmacoes={}, pedidos_confirmacao=[],
        hoje=datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d"))

    class GrafoFalso:
        def __init__(self, debug=False, config=None, callbacks=None):
            self.config, self.callbacks = config, callbacks or []
            self.quick_thinking_llm = object()
            self.camada = {"bloco": "", "simulador": None, "simulacao": None,
                           "simulacao_texto": ""}
            a.grafos.append(self)

        def preparar_camada(self, bloco, simulador):
            self.camada = {"bloco": bloco, "simulador": simulador, "simulacao": None,
                           "simulacao_texto": ""}
            a.camadas.append(bloco)

        def _emitir(self, n):
            for _ in range(n):
                for cb in self.callbacks:
                    cb.on_llm_end(resposta_llm())

        def propagate(self, ativo, data, asset_type="stock", portfolio=None):
            a.propagates.append((ativo, data, portfolio))
            c = a.cenarios[ativo]
            self._emitir(c.get("chamadas", 25))
            if c.get("interromper"):
                raise KeyboardInterrupt()
            if c.get("erros"):
                raise c["erros"].pop(0)
            if c.get("sempre_erro"):
                raise c["sempre_erro"]
            a.blocos_por_analise.append((ativo, self.camada["bloco"]))
            estado = dict(c["estado"])
            if self.camada["simulador"] is not None:      # como o no do Trader envolvido
                texto, dados = self.camada["simulador"](estado["trader_investment_plan"])
                self.camada.update(simulacao=dados, simulacao_texto=texto)
                estado["trader_investment_plan"] += "\n\n" + texto
            return estado, c["nota"]

        def save_reports(self, estado_final, ativo):
            return f"relatorios/{ativo}"

    def criar_chamador_falso(llm, tentativas=2):
        def chamar(mensagens):
            usuario = mensagens[1]["content"]
            ativo = re.search(r"Instrument: (\w+)\.", usuario).group(1)
            a.pedidos_extra.append((ativo, usuario))
            a.grafos[-1]._emitir(1)
            proposta = a.extras.get(ativo)
            if isinstance(proposta, Exception):
                raise proposta
            return proposta
        return chamar

    def criar_checagem_falsa(llm, tentativas=2):
        from checagem import ChecagemManha

        def chamar(mensagens):
            usuario = mensagens[1]["content"]
            ativo = re.search(r"Instrument: (\w+)\.", usuario).group(1)
            a.pedidos_checagem.append((ativo, usuario))
            a.grafos[-1]._emitir(1)
            resposta = a.checagens.get(ativo, False)
            if resposta is None or isinstance(resposta, Exception):
                if resposta:
                    raise resposta
                return None
            return ChecagemManha(fato_relevante=resposta, motivo=f"motivo {ativo}")
        return chamar

    def criar_confirmacao_falsa(llm, tentativas=2):
        from confirmacao import ConfirmacaoGestor

        def chamar(mensagens):
            usuario = mensagens[1]["content"]
            ativo = re.search(r"Instrument: (\w+)\.", usuario).group(1)
            a.pedidos_confirmacao.append((ativo, usuario))
            a.grafos[-1]._emitir(1)
            resposta = a.confirmacoes.get(ativo, "CONFIRM")
            if resposta is None or isinstance(resposta, Exception):
                if resposta:
                    raise resposta
                return None
            return ConfirmacaoGestor(decision=resposta, reasoning=f"motivo do gestor {ativo} "
                                                                  "[Theme D]")
        return chamar

    def noticias_falsas(ativo, desde, ate):
        a.noticias.append((ativo, desde, ate))
        return f"NOTICIAS-DE-{ativo}"

    def painel_falso(ativo, data, posicoes=None, datas_compra=None, simular_risco=None,
                     **kwargs):
        a.paineis.append((ativo, data, dict(posicoes or {}), dict(datas_compra or {})))
        if a.painel_falha:
            raise a.painel_falha
        risco = simular_risco(PRECOS_TESTE) if simular_risco else None
        return {"ativo": ativo, "data": data, "erros": {}, "precos": PRECOS_TESTE,
                "ultimo_pregao": data, "fechamento": 100.0, "momentum_12_1": 0.25,
                "ret5": 0.031, "z5": 1.4, "vol20": 0.32,
                "regime_spy": {"prob_agitado": 0.12, "vol_calmo": 0.12, "vol_agitado": 0.3},
                "regime_acao": {"prob_agitado": 0.4, "vol_calmo": 0.2, "vol_agitado": 0.5},
                "vix": {"vix": 17.5, "percentil": 0.4}, "risco_5d": risco,
                "correlacoes": {}, "posicao": None}

    def simular_falso(precos, stop=None, alvo=None, semente=0, **kwargs):
        a.simulacoes.append((stop, alvo, semente))
        return {"caminhos": 10000, "dias": 5, "preco_ref": 100.0, "stop": stop, "alvo": alvo,
                "prob_stop": 0.2 if stop else None, "prob_alvo": 0.3 if alvo else None,
                "var95": 41.0, "cvar95": 52.0, "resultado_medio": 1.5,
                "faixa": [93.0, 100.2, 107.0],
                "prob_queda": {0.02: 0.4, 0.04: 0.2, 0.06: 0.1},
                "prob_alta": {0.02: 0.45, 0.04: 0.25, 0.06: 0.12}}

    def carregar_precos_falso(simbolo, data):
        a.precos_carregados.append(simbolo)
        if a.painel_falha:
            raise ConnectionError("sem rede no teste")
        return PRECOS_TESTE

    monkeypatch.setattr(modulo, "calcular_painel", painel_falso)
    monkeypatch.setattr(modulo, "carregar_precos_padrao", carregar_precos_falso)
    monkeypatch.setattr(modulo, "simular", simular_falso)
    monkeypatch.setattr(modulo, "criar_chamador_checagem", criar_checagem_falsa)
    monkeypatch.setattr(modulo, "buscar_noticias", noticias_falsas)
    monkeypatch.setattr(modulo, "TradingAgentsGraph", GrafoFalso)
    monkeypatch.setattr(modulo, "criar_chamador", criar_chamador_falso)
    monkeypatch.setattr(modulo, "criar_chamador_confirmacao", criar_confirmacao_falsa)
    monkeypatch.setattr(modulo, "Corretora", lambda: a.corretora)
    monkeypatch.setattr(modulo.time, "sleep", lambda s: a.pausas.append(s))

    a.rodar = lambda *args: modulo.main(list(args))
    a.ids = lambda: [p[0] for p in a.propagates]
    return a


def ler_csv(caminho):
    with open(caminho, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def linhas_por_acao(caminho):
    return {x["symbol"]: x for x in ler_csv(caminho)}


def json_da(a, ativo):
    arquivos = sorted((a.pasta / "resultados").glob(f"{ativo}_{a.hoje}_*.json"))
    assert arquivos, f"sem JSON de {ativo}"
    return json.loads(arquivos[-1].read_text(encoding="utf-8"))


# ===================================================== rodada de 7 (ensaio)
def test_ensaio_das_7_acoes(amb, capsys):
    codigo = amb.rodar()
    tela = capsys.readouterr().out
    assert codigo == 0
    assert amb.ids() == SETE and not any(c[0] == "comprar" for c in amb.corretora.chamadas)

    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3_ensaio.csv")
    assert list(linhas) == SETE and not (amb.pasta / "decisions_log_fase3.csv").exists()
    estados = {s: linhas[s]["order_status"] for s in SETE}
    assert estados == {
        "AAPL": "ENSAIO_NAO_ENVIADA", "MSFT": "ENSAIO_NAO_ENVIADA", "GOOGL": "HOLD",
        "AMZN": "ENSAIO_NAO_ENVIADA", "NVDA": "IGNORADA_SEM_POSICAO",
        "META": "IGNORADA_NIVEIS_AUSENTES", "TSLA": "IGNORADA_NOTA_ILEGIVEL"}

    # compras de US$ 1.000 (acoes inteiras para baixo) com stop e alvo
    assert (linhas["AAPL"]["stop_loss"], linhas["AAPL"]["take_profit"]) == ("184.0", "230.0")
    assert linhas["AAPL"]["stop_source"] == "fluxo_oficial"
    assert linhas["AAPL"]["risk_reward"] == "1.88"          # (230-200)/(200-184)
    # stop que faltou veio da pergunta extra; o alvo da equipe NAO foi trocado por 999
    assert linhas["MSFT"]["stop_loss"] == "460.0" and linhas["MSFT"]["take_profit"] == "575.0"
    assert linhas["MSFT"]["stop_source"] == "pedido_extra"
    assert linhas["MSFT"]["target_source"] == "fluxo_oficial"
    assert linhas["AMZN"]["stop_source"] == linhas["AMZN"]["target_source"] == "pedido_extra"
    # META: a pergunta extra nao trouxe nada -> nao compra
    assert linhas["META"]["stop_loss"] == "" and linhas["META"]["qty_ordered"] == "0"
    assert linhas["TSLA"]["rating"] == "REVIEW" and linhas["TSLA"]["action"] == ""

    # so as 3 acoes que iam comprar e nao tinham os dois niveis geraram pergunta extra
    assert sorted(p[0] for p in amb.pedidos_extra) == ["AMZN", "META", "MSFT"]
    # as 3 compras que iam sair passaram pela confirmacao do Gestor com a simulacao da ORDEM
    # EXATA (stop e alvo definitivos); a META (sem niveis) e as outras, nao
    assert sorted(p[0] for p in amb.pedidos_confirmacao) == ["AAPL", "AMZN", "MSFT"]
    pedido_aapl = dict(amb.pedidos_confirmacao)["AAPL"]
    assert "ACADEMIC SIMULATION OF THE EXACT ORDER" in pedido_aapl
    assert "Order stop 184.00" in pedido_aapl and "Order target 230.00" in pedido_aapl
    assert "probability of hitting the stop 20%, of reaching the target 30%" in pedido_aapl
    assert (184.0, 230.0) in [(s[0], s[1]) for s in amb.simulacoes]
    # 25 chamadas por analise + 1 por pergunta extra + 1 por confirmacao, no arquivo do dia
    uso = json.loads((amb.pasta / "cache" / "uso_gemini_diario.json").read_text())
    assert uso["chamadas"] == 7 * 25 + 3 + 3
    assert linhas["MSFT"]["llm_calls"] == "27" and linhas["AAPL"]["llm_calls"] == "26"
    assert linhas["AAPL"]["tokens_in"] == "2500" and linhas["AAPL"]["analysis_reused"] == "False"

    # colunas de identificacao
    for x in linhas.values():
        assert x["condition"] == "C3_academico" and x["mode"] == "ENSAIO"
        assert x["provider"] == "google" and x["account_number"] == "PA-TESTE"
        assert x["model"] == "gemini-3.5-flash-lite" and x["analysis_date"] == amb.hoje
        assert x["audit_file"].startswith(f"{x['symbol']}_{amb.hoje}_")
    assert len({x["run_id"] for x in linhas.values()}) == 1       # uma rodada, um run_id

    # pausa entre as analises novas (6 entre 7)
    assert amb.pausas == [15] * 6

    assert "RESUMO DA RODADA - MODO ENSAIO" in tela
    assert "3 ordem(ns) SERIAM enviadas" in tela
    assert "Nada foi enviado" in tela


def test_config_e_carteira_entregues_aos_agentes(amb):
    amb.corretora.caixa = 87654.0
    amb.corretora.posicoes_ = {"NVDA": {"qty": 10.0, "preco_medio": 140.0, "preco_atual": 150.0}}
    amb.rodar("AAPL")
    cfg = amb.grafos[0].config
    assert cfg["llm_provider"] == "google"
    assert cfg["quick_think_llm"] == cfg["deep_think_llm"] == "gemini-3.5-flash-lite"
    assert cfg["max_debate_rounds"] == 1 and cfg["max_risk_discuss_rounds"] == 1
    assert cfg["llm_max_retries"] == 6
    assert cfg["output_language"] == "Brazilian Portuguese"        # agentes escrevem em portugues
    ativo, data, carteira = amb.propagates[0]
    assert ativo == "AAPL" and data == amb.hoje
    assert carteira.cash == 87654.0 and carteira.position_in("NVDA").quantity == 10.0
    assert "No current position in AAPL" in carteira.render("AAPL")
    assert len(amb.grafos) == 1 and amb.grafos[0].callbacks       # o contador foi entregue


def test_arquivo_de_auditoria_guarda_tudo(amb):
    amb.rodar("MSFT")
    p = json_da(amb, "MSFT")
    assert p["schema"] == 4 and p["status_analise"] == "ok" and p["modelo"] == "gemini-3.5-flash-lite"
    assert p["resumo"]["nota"] == "Overweight" and p["resumo"]["stop"] is None
    assert p["relatorios"]["market_report"] == "relatorio tecnico"
    assert p["niveis"]["stop"] == 460.0 and p["niveis"]["stop_fonte"] == "pedido_extra"
    assert p["niveis"]["alvo_fonte"] == "fluxo_oficial" and p["niveis"]["chamadas"] == 1
    assert p["uso_llm"]["chamadas"] == 25
    assert len(p["execucoes"]) == 1 and p["execucoes"][0]["modo"] == "ENSAIO"
    assert p["execucoes"][0]["plano"]["classe"] == "bracket"
    assert not list((amb.pasta / "resultados").glob("*.tmp"))


# ================================================================ envio real
def test_envio_real_compra_com_stop_e_alvo(amb, capsys):
    codigo = amb.rodar("--enviar")
    tela = capsys.readouterr().out
    assert codigo == 0
    assert amb.corretora.chamadas == [
        ("comprar", "AAPL", 5, 184.0, 230.0),
        ("comprar", "MSFT", 2, 460.0, 575.0),
        ("comprar", "AMZN", 4, 200.0, 260.0),
    ]
    assert not (amb.pasta / "decisions_log_fase3_ensaio.csv").exists()
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["AAPL"]["order_status"] == "ENVIADA" and linhas["AAPL"]["order_id"] == "ordem-AAPL"
    assert linhas["AAPL"]["qty_ordered"] == "5" and linhas["AAPL"]["mode"] == "ENVIO"
    assert linhas["META"]["order_status"] == "IGNORADA_NIVEIS_AUSENTES"
    assert "Ordens enviadas na conta PAPER: 3" in tela and "MODO: ENVIO REAL" in tela


def test_toda_compra_enviada_tem_stop_e_alvo_validos(amb):
    amb.rodar("--enviar")
    compras = [c for c in amb.corretora.chamadas if c[0] == "comprar"]
    assert compras
    for _, simbolo, qty, stop, alvo in compras:
        preco = PRECOS[simbolo]
        assert qty >= 1 and qty * preco <= 1000.0
        assert stop is not None and alvo is not None and stop < preco < alvo


def test_arredondamento_vem_do_env(amb, monkeypatch, capsys):
    monkeypatch.setenv("ARREDONDAMENTO", "proximo")
    amb.cenarios["MSFT"] = cenario("Buy", 460.0, 575.0)          # 1000/500 = 2 exato
    amb.cenarios["TSLA"] = cenario("Buy", 360.0, 480.0)          # 1000/400 = 2.5 -> 3
    amb.rodar("--enviar", "MSFT", "TSLA")
    assert [c for c in amb.corretora.chamadas if c[0] == "comprar"] == [
        ("comprar", "MSFT", 2, 460.0, 575.0), ("comprar", "TSLA", 3, 360.0, 480.0)]
    assert "a mais proxima" in capsys.readouterr().out
    monkeypatch.setenv("ARREDONDAMENTO", "talvez")
    assert amb.rodar("MSFT") == 2


def test_valor_por_compra_vem_do_env(amb, monkeypatch):
    monkeypatch.setenv("POSITION_SIZE_USD", "3000")
    amb.rodar("--enviar", "AAPL")
    assert amb.corretora.chamadas == [("comprar", "AAPL", 15, 184.0, 230.0)]


def test_nota_de_saida_cancela_stop_e_vende(amb):
    amb.corretora.posicoes_ = {"NVDA": {"qty": 8.0, "preco_medio": 140.0, "preco_atual": 150.0}}
    amb.corretora.ordens["NVDA"] = [{"id": "stop"}, {"id": "alvo"}]
    amb.rodar("--enviar", "NVDA")
    assert amb.corretora.chamadas == [("cancelar", "NVDA"), ("vender", "NVDA", 8.0)]
    x = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")["NVDA"]
    assert x["order_status"] == "ENVIADA" and x["qty_before"] == "8.0" and x["action"] == "SELL"


def test_hold_com_posicao_nao_mexe(amb):
    amb.corretora.posicoes_ = {"GOOGL": {"qty": 3.0, "preco_medio": 180.0, "preco_atual": 190.0}}
    amb.rodar("--enviar", "GOOGL")
    assert amb.corretora.chamadas == []


# ===================================================== reaproveitar o dia
def test_segunda_execucao_reaproveita_as_analises(amb, capsys):
    amb.rodar()
    antes = len(amb.propagates)
    pedidos_antes = len(amb.pedidos_extra)
    uso_antes = json.loads((amb.pasta / "cache" / "uso_gemini_diario.json").read_text())
    capsys.readouterr()

    amb.pausas.clear()
    assert amb.rodar("--enviar") == 0
    tela = capsys.readouterr().out
    assert len(amb.propagates) == antes                      # nenhuma analise nova
    assert amb.pausas == []                                   # nem pausa
    # a pergunta extra so se repete para a META (que continuava sem os niveis)
    assert [p[0] for p in amb.pedidos_extra[pedidos_antes:]] == ["META"]
    assert amb.corretora.chamadas == [
        ("comprar", "AAPL", 5, 184.0, 230.0),
        ("comprar", "MSFT", 2, 460.0, 575.0),               # stop da pergunta de antes
        ("comprar", "AMZN", 4, 200.0, 260.0)]
    uso = json.loads((amb.pasta / "cache" / "uso_gemini_diario.json").read_text())
    assert uso["chamadas"] == uso_antes["chamadas"] + 1       # so a pergunta da META

    real = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert all(x["analysis_reused"] == "True" for x in real.values())
    assert real["MSFT"]["stop_source"] == "pedido_extra" and real["MSFT"]["llm_calls"] == "0"
    assert real["AAPL"]["audit_file"] == linhas_por_acao(
        amb.pasta / "decisions_log_fase3_ensaio.csv")["AAPL"]["audit_file"]
    assert "reaproveitando" in tela
    assert [e["modo"] for e in json_da(amb, "AAPL")["execucoes"]] == ["ENSAIO", "ENVIO"]


def test_refazer_analisa_de_novo(amb):
    amb.rodar("AAPL", "GOOGL")
    amb.rodar("AAPL", "GOOGL", "--refazer", "--sem-pausa")
    assert amb.ids() == ["AAPL", "GOOGL", "AAPL", "GOOGL"]
    assert len(list((amb.pasta / "resultados").glob(f"AAPL_{amb.hoje}_*.json"))) == 2


def test_analise_de_outro_modelo_nao_e_reaproveitada(amb, monkeypatch):
    amb.rodar("AAPL")
    monkeypatch.setenv("MODELO_GEMINI", "gemini-outro")
    amb.rodar("AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]
    assert amb.grafos[1].config["quick_think_llm"] == "gemini-outro"


def test_analise_com_erro_nao_e_reaproveitada(amb):
    amb.cenarios["AAPL"]["erros"] = [RuntimeError("falhou 1"), RuntimeError("falhou 2")]
    assert amb.rodar("AAPL") == 1
    assert amb.rodar("AAPL") == 0                               # tenta de novo e agora da certo
    assert amb.ids().count("AAPL") == 3


def test_nao_duplica_compra_na_segunda_execucao_real(amb):
    amb.rodar("--enviar", "AAPL")
    amb.rodar("--enviar", "AAPL")
    assert [c for c in amb.corretora.chamadas if c[0] == "comprar"] == [
        ("comprar", "AAPL", 5, 184.0, 230.0)]
    x = ler_csv(amb.pasta / "decisions_log_fase3.csv")
    assert [r["order_status"] for r in x] == ["ENVIADA", "IGNORADA_ORDEM_ABERTA"]


def test_ja_posicionado_nao_compra_mais(amb):
    amb.corretora.posicoes_ = {"AAPL": {"qty": 5.0, "preco_medio": 190.0, "preco_atual": 200.0}}
    amb.rodar("--enviar", "AAPL")
    assert amb.corretora.chamadas == []
    assert ler_csv(amb.pasta / "decisions_log_fase3.csv")[0]["order_status"] == \
        "IGNORADA_JA_POSICIONADO"


def test_pergunta_extra_so_quando_vai_comprar(amb):
    amb.cenarios["GOOGL"] = cenario("Hold")
    amb.cenarios["NVDA"] = cenario("Sell")
    amb.cenarios["TSLA"] = cenario("Buy")
    amb.corretora.posicoes_ = {"TSLA": {"qty": 2.0, "preco_medio": 390.0, "preco_atual": 400.0}}
    amb.rodar("GOOGL", "NVDA", "TSLA")
    assert amb.pedidos_extra == []


# ================================================================ falhas
def test_uma_acao_falha_e_as_outras_seguem(amb, capsys):
    amb.cenarios["MSFT"]["sempre_erro"] = RuntimeError(f"servico caiu {SEGREDO}")
    codigo = amb.rodar("--enviar", "AAPL", "MSFT", "GOOGL")
    tela = capsys.readouterr().out
    assert codigo == 1
    assert amb.ids() == ["AAPL", "MSFT", "MSFT", "GOOGL"]       # 2 tentativas na MSFT
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["MSFT"]["order_status"] == "SEM_DECISAO_VALIDA: RuntimeError"
    assert linhas["AAPL"]["order_status"] == "ENVIADA" and linhas["GOOGL"]["order_status"] == "HOLD"
    erro = list((amb.pasta / "resultados").glob(f"MSFT_{amb.hoje}_*_erro.json"))
    assert len(erro) == 1 and json.loads(erro[0].read_text())["status_analise"] == "erro"
    assert "ATENCAO: houve falha em: MSFT" in tela
    assert SEGREDO not in tela and SEGREDO not in erro[0].read_text()
    assert SEGREDO not in (amb.pasta / "decisions_log_fase3.csv").read_text(encoding="utf-8-sig")


def test_tentativas_e_espera_vem_do_env(amb, monkeypatch):
    monkeypatch.setenv("TENTATIVAS", "3")
    monkeypatch.setenv("ESPERA_TENTATIVA", "7")
    amb.cenarios["AAPL"]["erros"] = [RuntimeError("a"), RuntimeError("b")]
    assert amb.rodar("AAPL") == 0
    assert amb.ids() == ["AAPL"] * 3 and amb.pausas == [7, 7]


def test_cota_diaria_do_gemini_esgotada_pula_as_novas(amb, capsys):
    amb.cenarios["MSFT"]["sempre_erro"] = RuntimeError(
        "429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    codigo = amb.rodar("--enviar", "AAPL", "MSFT", "NVDA", "TSLA")
    tela = capsys.readouterr().out
    assert codigo == 1
    assert amb.ids() == ["AAPL", "MSFT"]                        # sem nova tentativa, sem NVDA/TSLA
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["MSFT"]["order_status"].startswith("SEM_DECISAO_VALIDA")
    assert linhas["NVDA"]["order_status"] == "SEM_DECISAO_VALIDA: COTA_DO_DIA"
    assert linhas["TSLA"]["order_status"] == "SEM_DECISAO_VALIDA: COTA_DO_DIA"
    assert "LIMITE DIARIO DO GEMINI ACABOU" in tela and "meia-noite" in tela


def test_cota_esgotada_ainda_usa_analises_ja_feitas(amb):
    amb.rodar("AAPL")                                           # analisa e guarda
    amb.cenarios["MSFT"]["sempre_erro"] = RuntimeError("429 quota PerDay")
    codigo = amb.rodar("--enviar", "MSFT", "AAPL")
    assert codigo == 1
    assert ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas


def test_contador_local_no_limite_pula_e_forcar_ignora(amb):
    amb.rodar("GOOGL")                                          # cria o contador (25 chamadas)
    (amb.pasta / "cache" / "uso_gemini_diario.json").write_text(
        json.dumps({"dia": _dia_pacifico(amb), "chamadas": 500}), encoding="utf-8")
    codigo = amb.rodar("AAPL", "--sem-pausa")
    assert codigo == 1 and amb.ids() == ["GOOGL"]
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3_ensaio.csv")
    assert linhas["AAPL"]["order_status"] == "SEM_DECISAO_VALIDA: COTA_DO_DIA"
    assert amb.rodar("AAPL", "--forcar", "--sem-pausa") == 0
    assert amb.ids() == ["GOOGL", "AAPL"]


def _dia_pacifico(amb):
    return datetime.now(pytz.timezone("America/Los_Angeles")).strftime("%Y-%m-%d")


def test_limite_do_contador_vem_do_env(amb, monkeypatch):
    monkeypatch.setenv("GEMINI_LIMITE_DIARIO", "25")
    assert amb.rodar("AAPL", "MSFT") == 1
    assert amb.ids() == ["AAPL"]                                # a 1a gasta 25 e esgota o limite


# ============================================================ travas de seguranca
def test_conta_diferente_da_esperada_para_tudo(amb, capsys):
    amb.corretora.numero = "PA-OUTRA"
    assert amb.rodar("--enviar") == 2
    tela = capsys.readouterr().out
    assert "NAO e a conta esperada" in tela and "PA-OUTRA" in tela
    assert amb.grafos == [] and amb.propagates == [] and amb.corretora.chamadas == []


def test_conta_diferente_para_mesmo_no_ensaio(amb):
    amb.corretora.numero = "PA-OUTRA"
    assert amb.rodar() == 2 and amb.propagates == []


def test_enviar_exige_conta_esperada_mas_ensaio_so_avisa(amb, monkeypatch, capsys):
    monkeypatch.setenv("ALPACA_CONTA_ESPERADA", "")
    assert amb.rodar("--enviar") == 2
    assert "preencha ALPACA_CONTA_ESPERADA" in capsys.readouterr().out
    assert amb.propagates == []
    assert amb.rodar("AAPL") == 0
    assert "AVISO: ALPACA_CONTA_ESPERADA esta vazio" in capsys.readouterr().out


def test_conta_bloqueada_impede_envio(amb):
    conta_original = amb.corretora.conta
    amb.corretora.conta = lambda: {**conta_original(), "bloqueada": True}
    assert amb.rodar("--enviar", "AAPL") == 2 and amb.propagates == []
    assert amb.rodar("AAPL") == 0                                # ensaio so avisa


def test_numero_da_conta_mudou_antes_da_analise(amb, capsys):
    amb.corretora.numero_depois = (1, "PA-TROCADA")
    assert amb.rodar("--enviar", "AAPL", "MSFT") == 2
    assert "numero da conta mudou" in capsys.readouterr().out
    assert amb.propagates == [] and amb.corretora.chamadas == []


def test_numero_da_conta_mudou_depois_da_analise(amb, capsys):
    amb.corretora.numero_depois = (2, "PA-TROCADA")
    assert amb.rodar("--enviar", "AAPL", "MSFT", "NVDA") == 2
    assert "numero da conta mudou" in capsys.readouterr().out
    assert amb.corretora.chamadas == [] and amb.ids() == ["AAPL"]   # analise guardada, nada enviado


def test_dia_sem_pregao(amb, capsys):
    amb.corretora.pregao = False
    assert amb.rodar("--enviar") == 2
    tela = capsys.readouterr().out
    assert "nao e dia de pregao" in tela and amb.propagates == []
    assert amb.rodar("AAPL") == 0                                # ensaio segue, com aviso
    assert amb.rodar("--enviar", "--forcar", "AAPL") == 0
    assert ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas


def test_calendario_indisponivel_bloqueia_so_o_envio(amb):
    def quebra(dia):
        raise RuntimeError("sem rede")
    amb.corretora.dia_de_pregao = quebra
    assert amb.rodar("--enviar", "AAPL") == 2 and amb.propagates == []
    assert amb.rodar("AAPL") == 0


def test_chaves_faltando(amb, monkeypatch, capsys):
    monkeypatch.setenv("GOOGLE_API_KEY", "cole_sua_chave_aqui")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "")
    assert amb.rodar() == 2
    tela = capsys.readouterr().out
    assert "GOOGLE_API_KEY=" in tela and "ALPACA_SECRET_KEY=" in tela
    assert amb.grafos == []


def test_alpaca_nao_conecta(amb, monkeypatch, capsys):
    def quebra():
        raise RuntimeError(f"401 Unauthorized {SEGREDO}")
    monkeypatch.setattr(amb.modulo, "Corretora", quebra)
    assert amb.rodar("--enviar") == 2
    tela = capsys.readouterr().out
    assert "NAO CONSEGUI CONECTAR NA ALPACA" in tela and SEGREDO not in tela


def test_equipe_de_agentes_nao_inicia(amb, monkeypatch, capsys):
    def quebra(**kw):
        raise ValueError(f"chave invalida {SEGREDO}")
    monkeypatch.setattr(amb.modulo, "TradingAgentsGraph", quebra)
    assert amb.rodar("--enviar") == 2
    tela = capsys.readouterr().out
    assert "NAO CONSEGUI PREPARAR A EQUIPE" in tela and SEGREDO not in tela


# ---------------------------------------------------------- argumentos
def test_opcao_desconhecida(amb, capsys):
    assert amb.rodar("--enviarr") == 2
    assert "Opcao desconhecida: --enviarr" in capsys.readouterr().out
    assert amb.grafos == []


def test_acao_estranha(amb, capsys):
    assert amb.rodar("../x") == 2 and "ERRO nas acoes" in capsys.readouterr().out


def test_acoes_pela_linha_de_comando_e_pelo_env(amb, monkeypatch):
    amb.rodar("tsla", "nvda", "--sem-pausa")
    assert amb.ids() == ["TSLA", "NVDA"]
    monkeypatch.setenv("TRADE_SYMBOLS", "META,AAPL")
    amb.rodar("--sem-pausa")
    assert amb.ids()[2:] == ["META", "AAPL"]


def test_valor_da_posicao_invalido(amb, monkeypatch, capsys):
    monkeypatch.setenv("POSITION_SIZE_USD", "0")
    assert amb.rodar() == 2 and "POSITION_SIZE_USD" in capsys.readouterr().out


def test_condicao_vem_do_env(amb, monkeypatch):
    monkeypatch.setenv("CONDICAO", "C3_teste")
    amb.rodar("GOOGL")
    assert ler_csv(amb.pasta / "decisions_log_fase3_ensaio.csv")[0]["condition"] == "C3_teste"


# ----------------------------------------------------- erros de ordem e de arquivo
def test_erro_ao_enviar_ordem_marca_falha_e_segue(amb, capsys):
    amb.corretora.falha_em = {"comprar": {"AAPL": RuntimeError("rejeitada")}}
    codigo = amb.rodar("--enviar", "AAPL", "MSFT")
    assert codigo == 1
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["AAPL"]["order_status"].startswith("ERRO_AO_ENVIAR: ")
    assert linhas["AAPL"]["qty_ordered"] == "0" and linhas["MSFT"]["order_status"] == "ENVIADA"


def test_venda_que_falha_depois_de_cancelar_avisa_forte(amb, capsys):
    amb.corretora.posicoes_ = {"NVDA": {"qty": 8.0, "preco_medio": 140.0, "preco_atual": 150.0}}
    amb.corretora.ordens["NVDA"] = [{"id": "stop"}]
    amb.corretora.falha_em = {"vender": {"NVDA": RuntimeError("recusada")}}
    assert amb.rodar("--enviar", "NVDA") == 1
    tela = capsys.readouterr().out
    assert "JA FOI CANCELADO" in tela and "SEM protecao" in tela


def test_csv_aberto_no_excel_nao_perde_a_ordem(amb, monkeypatch, capsys):
    def trava(caminho, linha):
        raise PermissionError("arquivo em uso")
    monkeypatch.setattr(amb.modulo, "gravar_log", trava)
    codigo = amb.rodar("--enviar", "AAPL")
    tela = capsys.readouterr().out
    assert codigo == 1                                           # avisa que o CSV ficou sem a linha
    assert ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas
    assert "nao consegui gravar no CSV" in tela
    ex = json_da(amb, "AAPL")["execucoes"][0]
    assert ex["status"] == "ENVIADA" and ex["csv_gravado"] is False
    assert ex["linha_csv"]["order_id"] == "ordem-AAPL"


def test_caixa_comprometida_entre_as_acoes(amb):
    amb.corretora.caixa = 1500.0
    for s in ("AAPL", "NVDA"):
        amb.cenarios[s] = cenario("Buy", PRECOS[s] * 0.9, PRECOS[s] * 1.2)
    amb.rodar("--enviar", "AAPL", "NVDA")
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["AAPL"]["order_status"] == "ENVIADA"          # US$ 1.000
    assert linhas["NVDA"]["order_status"] == "IGNORADA_SEM_CAIXA"   # sobrou US$ 500


def test_pergunta_extra_com_erro_nao_derruba(amb):
    amb.extras["AMZN"] = RuntimeError("falha na pergunta extra")
    assert amb.rodar("--enviar", "AMZN") == 0
    x = ler_csv(amb.pasta / "decisions_log_fase3.csv")[0]
    assert x["order_status"] == "IGNORADA_NIVEIS_AUSENTES"
    assert "falhou" in json_da(amb, "AMZN")["niveis"]["nota"]


def test_pergunta_extra_pulada_com_limite_diario(amb):
    amb.rodar("GOOGL")
    (amb.pasta / "cache" / "uso_gemini_diario.json").write_text(
        json.dumps({"dia": _dia_pacifico(amb), "chamadas": 500}), encoding="utf-8")
    amb.cenarios["AMZN"]["chamadas"] = 0
    amb.rodar("AMZN", "--forcar")                                # analisa, mas...
    assert len(amb.pedidos_extra) == 1                           # --forcar tambem libera a pergunta
    amb.rodar("AMZN")                                            # reaproveita; sem --forcar
    x = ler_csv(amb.pasta / "decisions_log_fase3_ensaio.csv")[-1]
    assert x["analysis_reused"] == "True" and x["stop_source"] == "pedido_extra"


def test_pergunta_extra_pulada_quando_o_limite_acabou_de_vez(amb):
    amb.cenarios["AMZN"]["chamadas"] = 0
    (amb.pasta / "cache").mkdir(exist_ok=True)
    (amb.pasta / "cache" / "uso_gemini_diario.json").write_text(
        json.dumps({"dia": _dia_pacifico(amb), "chamadas": 499}), encoding="utf-8")
    amb.rodar("AMZN")                                            # 499 < 500: analisa (0 chamadas)
    assert len(amb.pedidos_extra) == 1
    amb.extras["AMZN"] = None
    (amb.pasta / "cache" / "uso_gemini_diario.json").write_text(
        json.dumps({"dia": _dia_pacifico(amb), "chamadas": 500}), encoding="utf-8")
    amb.rodar("AMZN", "--refazer")                               # agora esgotado: nem analisa
    assert len(amb.pedidos_extra) == 1


def test_ctrl_c_mostra_o_que_foi_feito(amb, capsys):
    amb.cenarios["MSFT"]["interromper"] = True
    codigo = amb.rodar("--enviar", "AAPL", "MSFT", "NVDA")
    tela = capsys.readouterr().out
    assert codigo == 1 and "INTERROMPIDO" in tela
    assert "RESUMO DA RODADA" in tela and "NVDA" not in amb.ids()
    assert ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas


def test_chave_nunca_aparece_nos_arquivos_gerados(amb, capsys):
    amb.cenarios["MSFT"]["sempre_erro"] = RuntimeError(f"erro com {SEGREDO} dentro")
    amb.rodar("--enviar", "AAPL", "MSFT")
    tudo = capsys.readouterr().out
    for arquivo in list(amb.pasta.rglob("*.csv")) + list(amb.pasta.rglob("*.json")):
        tudo += arquivo.read_text(encoding="utf-8-sig")
    assert SEGREDO not in tudo and "segredoalpacafalso" not in tudo


def test_preco_indisponivel_nao_compra(amb):
    amb.corretora.precos = {}
    amb.rodar("--enviar", "AAPL")
    assert amb.corretora.chamadas == []
    assert ler_csv(amb.pasta / "decisions_log_fase3.csv")[0]["order_status"] == \
        "IGNORADA_SEM_PRECO"


def test_leitura_da_conta_falha_depois_da_analise(amb, capsys):
    def quebra(simbolo):
        raise RuntimeError("alpaca fora do ar")
    amb.corretora.ordens_abertas = quebra
    assert amb.rodar("--enviar", "AAPL") == 1
    assert "NAO CONSEGUI LER A CONTA DEPOIS" in capsys.readouterr().out
    assert amb.corretora.chamadas == []
    # a analise (cara) ficou guardada e e reaproveitada quando a Alpaca voltar
    del amb.corretora.ordens_abertas
    assert amb.rodar("--enviar", "AAPL") == 0
    assert amb.ids() == ["AAPL"] and ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas


# ------------------------------------------------------------ funcoes soltas
def test_ler_argumentos(amb):
    f = amb.modulo.ler_argumentos
    assert f(["--ENVIAR", "tsla", "--refazer"]) == ({"--enviar", "--refazer"}, ["tsla"], [])
    assert f(["--xis", "-h"]) == (set(), [], ["--xis", "-h"])


def test_checar_conta(amb):
    f = amb.modulo.checar_conta
    conta = {"numero": "PA1", "status": "ACTIVE", "bloqueada": False}
    assert f(conta, True, "PA1") == (True, [])
    assert f(conta, True, "PA2")[0] is False and f(conta, False, "PA2")[0] is False
    assert f(conta, True, "")[0] is False and f(conta, False, "")[0] is True
    assert f({**conta, "status": "ACCOUNT_UPDATED"}, True, "PA1")[0] is False
    assert f({**conta, "status": "ACCOUNT_UPDATED"}, False, "PA1")[0] is True


def test_niveis_ja_obtidos(amb):
    f = amb.modulo.niveis_ja_obtidos
    resumo = {"stop": 90.0, "alvo": None}
    assert f(resumo, None) == (90.0, None, "fluxo_oficial", "")
    salvo = {"niveis": {"stop": 1.0, "stop_fonte": "pedido_extra", "alvo": 130.0,
                        "alvo_fonte": "pedido_extra"}}
    assert f(resumo, salvo) == (90.0, 130.0, "fluxo_oficial", "pedido_extra")
    lixo = {"niveis": {"alvo": "muito", "alvo_fonte": "pedido_extra"}}
    assert f(resumo, lixo) == (90.0, None, "fluxo_oficial", "")
    assert f({"stop": None, "alvo": None}, {"niveis": None}) == (None, None, "", "")


def test_batimento_mostra_sinal_de_vida(amb, capsys):
    import time as t
    contador = SimpleNamespace(chamadas=3)
    with amb.modulo.Batimento(contador, intervalo=0.01):
        t.sleep.__self__ if False else None
        _esperar(0.08)
    assert "3 chamadas ao Gemini" in capsys.readouterr().out


def _esperar(segundos):
    import threading
    threading.Event().wait(segundos)


# -------------------------------------------------------- rede de seguranca
def test_erro_inesperado_numa_acao_nao_derruba_as_outras(amb, monkeypatch, capsys):
    original = amb.modulo.extrair_decisao

    def quebra(estado_final, nota):
        if amb.propagates[-1][0] == "MSFT":          # logo depois da analise da MSFT
            raise KeyError("inesperado")
        return original(estado_final, nota)

    monkeypatch.setattr(amb.modulo, "extrair_decisao", quebra)
    codigo = amb.rodar("AAPL", "MSFT", "GOOGL")
    tela = capsys.readouterr().out
    assert codigo == 1 and amb.ids() == ["AAPL", "MSFT", "GOOGL"]
    assert "ERRO INESPERADO em MSFT" in tela and "ERRO_INESPERADO" in tela
    assert set(linhas_por_acao(amb.pasta / "decisions_log_fase3_ensaio.csv")) == {"AAPL", "GOOGL"}


def test_contador_de_uso_com_defeito_nao_refaz_a_analise(amb, monkeypatch, capsys):
    def quebra(self, quantidade):
        raise OSError("disco cheio")

    monkeypatch.setattr(amb.modulo.UsoDiario, "registrar", quebra)
    assert amb.rodar("AAPL") == 0
    assert amb.ids() == ["AAPL"]
    assert "nao consegui atualizar o contador" in capsys.readouterr().out


def test_chamadas_de_tentativa_que_falhou_entram_na_conta(amb, capsys):
    amb.cenarios["AAPL"]["erros"] = [RuntimeError("falha passageira")]
    assert amb.rodar("AAPL") == 0
    # 25 da tentativa que falhou + 25 da que deu certo + 1 da confirmacao do Gestor
    assert "Chamadas ao Gemini nesta execucao: 51 | total contado hoje: 51" in \
        capsys.readouterr().out
    assert ler_csv(amb.pasta / "decisions_log_fase3_ensaio.csv")[0]["llm_calls"] == "51"


def test_idioma_vem_do_env_e_analise_de_outro_idioma_nao_e_reaproveitada(amb, monkeypatch):
    amb.rodar("AAPL")
    assert json_da(amb, "AAPL")["idioma"] == "Brazilian Portuguese"
    monkeypatch.setenv("TRADINGAGENTS_OUTPUT_LANGUAGE", "English")
    amb.rodar("AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]
    assert amb.grafos[1].config["output_language"] == "English"


def test_analise_antiga_sem_idioma_conta_como_ingles(amb):
    amb.rodar("AAPL")
    arquivo = sorted((amb.pasta / "resultados").glob(f"AAPL_{amb.hoje}_*.json"))[-1]
    pacote = json.loads(arquivo.read_text(encoding="utf-8"))
    del pacote["idioma"]
    arquivo.write_text(json.dumps(pacote), encoding="utf-8")
    amb.rodar("AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]                     # refeita em portugues



# ===================================================== etapas noite e manha
def _ontem(a):
    from datetime import date, timedelta
    return (date.fromisoformat(a.hoje) - timedelta(days=1)).isoformat()


def noite_vira_ontem(a):
    """Simula que a analise da noite foi feita no pregao anterior."""
    ontem = _ontem(a)
    for arquivo in (a.pasta / "resultados").glob("*.json"):
        pacote = json.loads(arquivo.read_text(encoding="utf-8"))
        if pacote.get("data_analise") == a.hoje:
            pacote["data_analise"] = ontem
        novo = arquivo.with_name(arquivo.name.replace(a.hoje, ontem))
        novo.write_text(json.dumps(pacote), encoding="utf-8")
        if novo != arquivo:
            arquivo.unlink()
    a.corretora.anterior = ontem


def test_noite_analisa_e_nao_envia_nada(amb, capsys):
    assert amb.rodar("--noite") == 0
    tela = capsys.readouterr().out
    assert amb.ids() == SETE and amb.corretora.chamadas == []
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3_noite.csv")
    assert linhas["AAPL"]["order_status"] == "NOITE_PLANEJADA"
    assert linhas["AAPL"]["stage"] == "NOITE" and linhas["AAPL"]["mode"] == "NOITE"
    assert not (amb.pasta / "decisions_log_fase3.csv").exists()
    p = json_da(amb, "AAPL")
    assert p["etapa"] == "noite" and p["preco_ref_noite"] == 200.0
    assert "--manha --enviar" in tela and "Nada foi enviado" in tela


def test_noite_com_enviar_e_recusada(amb, capsys):
    assert amb.rodar("--noite", "--enviar") == 2
    assert "nunca envia" in capsys.readouterr().out and amb.grafos == []


def test_noite_e_manha_juntas_sao_recusadas(amb):
    assert amb.rodar("--noite", "--manha") == 2


def test_manha_sem_fato_novo_envia_a_decisao_da_noite(amb, capsys):
    amb.rodar("--noite")
    noite_vira_ontem(amb)
    pedidos_extra = len(amb.pedidos_extra)
    capsys.readouterr()
    assert amb.rodar("--manha", "--enviar") == 0
    tela = capsys.readouterr().out
    assert amb.ids() == SETE                                   # nenhuma analise nova de manha
    assert len(amb.pedidos_checagem) == 7                      # 1 checagem por acao
    assert {n[1] for n in amb.noticias} == {_ontem(amb)}       # noticias desde a noite
    assert amb.corretora.chamadas == [
        ("comprar", "AAPL", 5, 184.0, 230.0),
        ("comprar", "MSFT", 2, 460.0, 575.0),
        ("comprar", "AMZN", 4, 200.0, 260.0)]
    # niveis da noite reaproveitados: so a META pergunta de novo
    assert [p[0] for p in amb.pedidos_extra[pedidos_extra:]] == ["META"]
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["AAPL"]["stage"] == "MANHA"
    assert linhas["AAPL"]["morning_check"] == "sem_fato_relevante"
    assert linhas["AAPL"]["night_rating"] == "Buy" and linhas["AAPL"]["llm_calls"] == "1"
    assert linhas["AAPL"]["analysis_reused"] == "True"
    assert linhas["AAPL"]["check_reason"] == "motivo AAPL"
    assert "confirmada(s)" in tela and "vale a decisao da noite" in tela
    arquivo = sorted((amb.pasta / "resultados").glob(f"AAPL_{_ontem(amb)}_*.json"))[-1]
    chk = json.loads(arquivo.read_text(encoding="utf-8"))["checagens"][amb.hoje]
    assert chk["resultado"] == "sem_fato_relevante" and chk["chamadas"] == 1


def test_manha_com_fato_novo_reune_a_equipe_de_novo(amb):
    amb.rodar("--noite", "AAPL", "MSFT")
    noite_vira_ontem(amb)
    amb.checagens["AAPL"] = True
    amb.cenarios["AAPL"] = cenario("Hold")                     # a nova analise muda de ideia
    assert amb.rodar("--manha", "--enviar", "AAPL", "MSFT") == 0
    assert amb.ids() == ["AAPL", "MSFT", "AAPL"]
    assert amb.propagates[-1][1] == amb.hoje
    assert amb.corretora.chamadas == [("comprar", "MSFT", 2, 460.0, 575.0)]
    x = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")["AAPL"]
    assert x["morning_check"] == "fato_relevante" and x["night_rating"] == "Buy"
    assert x["rating"] == "Hold" and x["order_status"] == "HOLD" and x["llm_calls"] == "26"
    p = json_da(amb, "AAPL")
    assert p["etapa"] == "manha" and p["checagem"]["resultado"] == "fato_relevante"
    assert p["origem_noite"].startswith(f"AAPL_{_ontem(amb)}")


def test_manha_variacao_grande_de_preco_manda_reanalisar(amb):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    amb.corretora.precos_agora = {"AAPL": 190.0}                # -5% desde a noite
    amb.rodar("--manha", "AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]
    p = json_da(amb, "AAPL")
    assert p["checagem"]["gatilho"] is True and "-5.00%" in p["checagem"]["motivo"]


def test_gatilho_de_variacao_vem_do_env(amb, monkeypatch):
    monkeypatch.setenv("GATILHO_VARIACAO", "10")
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    amb.corretora.precos_agora = {"AAPL": 190.0}
    amb.rodar("--manha", "AAPL")
    assert amb.ids() == ["AAPL"]                               # 5% < 10%: vale a noite


@pytest.mark.parametrize("resposta", [None, RuntimeError("falhou")])
def test_manha_checagem_que_falha_manda_reanalisar(amb, resposta):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    amb.checagens["AAPL"] = resposta
    amb.rodar("--manha", "AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]
    assert json_da(amb, "AAPL")["checagem"]["resultado"] == "checagem_falhou"


def test_manha_sem_analise_da_noite_analisa_agora(amb):
    amb.corretora.anterior = _ontem(amb)
    amb.rodar("--manha", "--enviar", "AAPL")
    assert amb.ids() == ["AAPL"] and amb.pedidos_checagem == []
    x = ler_csv(amb.pasta / "decisions_log_fase3.csv")[0]
    assert x["morning_check"] == "sem_analise_noite" and x["order_status"] == "ENVIADA"


def test_manha_nao_usa_analise_da_noite_desatualizada(amb):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    amb.corretora.anterior = "2099-01-01"                     # o pregao anterior era outro dia
    amb.rodar("--manha", "AAPL")
    assert amb.ids() == ["AAPL", "AAPL"] and amb.pedidos_checagem == []


def test_manha_repetida_nao_refaz_checagem_nem_reanalise(amb):
    amb.rodar("--noite", "AAPL", "MSFT")
    noite_vira_ontem(amb)
    amb.checagens["MSFT"] = True
    amb.rodar("--manha", "AAPL", "MSFT")                        # ensaio da manha
    antes_ids, antes_chk = list(amb.ids()), len(amb.pedidos_checagem)
    amb.rodar("--manha", "--enviar", "AAPL", "MSFT")            # envio, mesma manha
    assert amb.ids() == antes_ids and len(amb.pedidos_checagem) == antes_chk
    assert ("comprar", "AAPL", 5, 184.0, 230.0) in amb.corretora.chamadas
    x = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert x["MSFT"]["morning_check"] == "fato_relevante" and x["MSFT"]["analysis_reused"] == "True"


def test_noite_nao_reaproveita_a_reanalise_da_manha(amb):
    amb.rodar("--manha", "AAPL")                                # sem noite: analisa de manha
    amb.rodar("--noite", "AAPL")                                # a noite do mesmo dia: nova
    assert amb.ids() == ["AAPL", "AAPL"]


def test_manha_com_limite_do_gemini_esgotado_nao_opera(amb):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    (amb.pasta / "cache" / "uso_gemini_diario.json").write_text(
        json.dumps({"dia": _dia_pacifico(amb), "chamadas": 500}), encoding="utf-8")
    assert amb.rodar("--manha", "--enviar", "AAPL") == 1
    assert amb.corretora.chamadas == [] and amb.pedidos_checagem == []
    assert ler_csv(amb.pasta / "decisions_log_fase3.csv")[0]["order_status"] == \
        "SEM_DECISAO_VALIDA: COTA_DO_DIA"


def test_manha_nao_usa_noite_feita_em_outro_idioma(amb, monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_OUTPUT_LANGUAGE", "English")
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    monkeypatch.delenv("TRADINGAGENTS_OUTPUT_LANGUAGE")
    amb.rodar("--manha", "AAPL")
    assert amb.ids() == ["AAPL", "AAPL"] and amb.pedidos_checagem == []



def test_noite_em_dia_sem_pregao_e_pulada_sem_gastar_gemini(amb, capsys):
    amb.corretora.pregao = False
    assert amb.rodar("--noite") == 0
    assert "pulada" in capsys.readouterr().out and amb.propagates == []
    assert amb.rodar("--noite", "--forcar", "AAPL") == 0 and amb.ids() == ["AAPL"]


# ======================================================= camada academica (Fase 3)
MARCA_FICHA = "ACADEMIC FRAMEWORK FOR THIS TEAM"


def test_camada_academica_chega_em_cada_analise_e_fica_registrada(amb, capsys):
    amb.corretora.posicoes_ = {"NVDA": {"qty": 8.0, "preco_medio": 140.0, "preco_atual": 150.0}}
    amb.corretora.datas_compra = {"NVDA": "2026-10-19"}
    assert amb.rodar() == 0
    tela = capsys.readouterr().out
    assert "Camada academica: ficha F3-v3" in tela and "painel pronto" in tela
    # cada analise recebeu ficha + painel DA PROPRIA acao
    assert [b[0] for b in amb.blocos_por_analise] == SETE
    for ativo, bloco in amb.blocos_por_analise:
        assert MARCA_FICHA in bloco and f"QUANTITATIVE PANEL FOR {ativo}" in bloco
        assert "ROLE EMPHASIS" in bloco
    # o painel recebeu a carteira e a data da compra lida na Alpaca
    painel_nvda = [p for p in amb.paineis if p[0] == "NVDA"][0]
    assert "NVDA" in painel_nvda[2] and painel_nvda[3] == {"NVDA": "2026-10-19"}

    p = json_da(amb, "AAPL")
    cam = p["camada_academica"]
    assert p["ficha_versao"] == cam["ficha_versao"] == "F3-v3" and len(p["ficha_sha"]) == 12
    assert cam["camada_versao"] == "F3-c2"
    assert "QUANTITATIVE PANEL FOR AAPL" in cam["painel_texto"]
    assert "precos" not in cam["painel"]                       # a tabela nao vai para o JSON
    assert cam["simulacao_trader"]["simulou"] and cam["simulacao_trader"]["stop"] == 184.0
    assert "ACADEMIC SIMULATION" in p["relatorios"]["trader_investment_plan"]
    assert p["simulacao_final"]["stop"] == 184.0 and p["simulacao_final"]["alvo"] == 230.0
    conf = p["confirmacao_gestor"]                         # o Gestor viu a ordem exata
    assert conf["decisao"] == "CONFIRM" and (conf["stop"], conf["alvo"]) == (184.0, 230.0)
    assert conf["chamadas"] == 1 and conf["temas"]["D"] == 1 and conf["camada_versao"] == "F3-c2"
    assert p["execucoes"][-1]["confirmacao"] == "CONFIRM"

    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3_ensaio.csv")
    a = linhas["AAPL"]
    assert a["academic_version"] == "F3-v3" and a["academic_sha"] == p["ficha_sha"]
    assert a["theme_tags"] == "A=0;B=0;C=0;D=0;E=0"
    assert a["regime_spy"] == "0.12" and a["regime_stock"] == "0.4" and a["vix"] == "17.5"
    assert a["risk5_var95"] == "41.0" and a["trader_sim_stop_prob"] == "0.2"
    assert a["final_sim_stop_prob"] == "0.2" and a["final_sim_target_prob"] == "0.3"
    assert a["final_sim_var95"] == "41.0" and a["final_sim_mean"] == "1.5"
    # Hold e Sell: sem simulacao da proposta nem simulacao final
    g = linhas["GOOGL"]
    assert g["trader_sim_stop_prob"] == "" and g["final_sim_var95"] == ""
    assert json_da(amb, "GOOGL")["camada_academica"]["simulacao_trader"]["simulou"] is False


def test_temas_citados_pelos_agentes_vao_para_o_csv(amb):
    est = amb.cenarios["AAPL"]["estado"]
    est["market_report"] = "Tendencia de alta [Theme A] e [Tema A]; volatilidade [Theme D]."
    est["investment_debate_state"] = {"history": "Bull: [Theme A]. Bear: [Theme B]",
                                      "bull_history": "x", "count": 2}
    amb.rodar("AAPL")
    linha = ler_csv(amb.pasta / "decisions_log_fase3_ensaio.csv")[0]
    assert linha["theme_tags"] == "A=3;B=1;C=0;D=1;E=0"


def test_ficha_alterada_nao_reaproveita_a_analise_do_dia(amb):
    amb.rodar("AAPL")
    amb.rodar("AAPL")
    assert amb.ids() == ["AAPL"]                               # mesma ficha: reaproveita
    ficha = amb.pasta / "materiais" / "ficha_academica.md"
    ficha.write_text(ficha.read_text(encoding="utf-8") + "\nNova regra.", encoding="utf-8")
    amb.rodar("AAPL")
    assert amb.ids() == ["AAPL", "AAPL"]                       # ficha nova: analisa de novo


def test_sem_ficha_nao_roda(amb, capsys):
    (amb.pasta / "materiais" / "ficha_academica.md").unlink()
    assert amb.rodar() == 2
    assert amb.propagates == [] and "ficha academica" in capsys.readouterr().out


def test_sem_bibliotecas_de_calculo_nao_roda(amb, monkeypatch, capsys):
    original = amb.modulo.importlib.util.find_spec
    monkeypatch.setattr(amb.modulo.importlib.util, "find_spec",
                        lambda nome, *a: None if nome == "arch" else original(nome, *a))
    assert amb.rodar() == 2
    tela = capsys.readouterr().out
    assert amb.propagates == [] and "pip install statsmodels arch" in tela


def test_painel_que_falha_nao_trava_a_analise(amb, capsys):
    amb.painel_falha = RuntimeError("yahoo fora do ar")
    assert amb.rodar("AAPL", "GOOGL") == 0
    assert amb.ids() == ["AAPL", "GOOGL"]
    for _, bloco in amb.blocos_por_analise:
        assert MARCA_FICHA in bloco and "unavailable today" in bloco
    linha = linhas_por_acao(amb.pasta / "decisions_log_fase3_ensaio.csv")["AAPL"]
    assert linha["panel_errors"] == "painel"
    # sem precos do painel, a simulacao final tenta carregar os precos; se nao der, segue
    assert linha["order_status"] == "ENSAIO_NAO_ENVIADA" and amb.precos_carregados == ["AAPL"]
    assert linha["final_sim_var95"] == ""


def test_checagem_da_manha_recebe_a_ficha_e_o_painel_da_noite(amb):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    amb.rodar("--manha", "AAPL")
    ativo, pedido = amb.pedidos_checagem[-1]
    assert ativo == "AAPL" and MARCA_FICHA in pedido
    assert "QUANTITATIVE PANEL FOR AAPL" in pedido
    assert pedido.index(MARCA_FICHA) < pedido.index("News since last night")


def test_pergunta_extra_de_niveis_recebe_a_camada(amb):
    amb.rodar("MSFT")
    ativo, pedido = amb.pedidos_extra[-1]
    assert ativo == "MSFT" and MARCA_FICHA in pedido and "QUANTITATIVE PANEL FOR MSFT" in pedido
    assert "ACADEMIC SIMULATION" in pedido                    # veio junto da proposta do Trader


# ================================================ confirmacao do Gestor (camada F3-c2)
def test_gestor_cancela_a_compra_depois_de_ver_a_simulacao(amb, capsys):
    amb.confirmacoes["AAPL"] = "CANCEL"
    assert amb.rodar("--enviar", "AAPL", "GOOGL") == 0
    tela = capsys.readouterr().out
    assert amb.corretora.chamadas == []                        # nada foi comprado
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    a = linhas["AAPL"]
    assert a["order_status"] == "IGNORADA_CANCELADA_PELO_GESTOR" and a["qty_ordered"] == "0"
    assert a["rating"] == "Buy" and a["action"] == "BUY"       # a nota do Gestor fica registrada
    assert a["final_sim_stop_prob"] == "0.2" and a["final_sim_target_prob"] == "0.3"
    assert a["llm_calls"] == "26"                              # 25 da analise + 1 da confirmacao
    p = json_da(amb, "AAPL")
    assert p["confirmacao_gestor"]["decisao"] == "CANCEL"
    assert "motivo do gestor AAPL" in p["confirmacao_gestor"]["motivo"]
    assert p["execucoes"][-1]["plano"]["executar"] is False
    assert "Compras NAO feitas na confirmacao do Gestor (simulacao da ordem): AAPL" in tela
    # Hold nao passa pela confirmacao
    assert [x[0] for x in amb.pedidos_confirmacao] == ["AAPL"]


def test_sem_resposta_da_confirmacao_nao_compra(amb):
    amb.confirmacoes["AAPL"] = None
    amb.confirmacoes["AMZN"] = RuntimeError("gemini fora")
    assert amb.rodar("--enviar", "AAPL", "AMZN") == 0          # nao e falha: so nao compra
    assert amb.corretora.chamadas == []
    linhas = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")
    assert linhas["AAPL"]["order_status"] == "IGNORADA_SEM_CONFIRMACAO"
    assert linhas["AMZN"]["order_status"] == "IGNORADA_SEM_CONFIRMACAO"
    assert json_da(amb, "AAPL")["confirmacao_gestor"]["decisao"] is None


def test_confirmacao_que_falhou_e_pedida_de_novo_na_proxima_execucao(amb):
    amb.confirmacoes["AAPL"] = None
    amb.rodar("--enviar", "AAPL")
    assert amb.corretora.chamadas == []
    amb.confirmacoes["AAPL"] = "CONFIRM"
    amb.rodar("--enviar", "AAPL")                              # analise reaproveitada
    assert amb.ids() == ["AAPL"] and len(amb.pedidos_confirmacao) == 2
    assert amb.corretora.chamadas == [("comprar", "AAPL", 5, 184.0, 230.0)]


def test_noite_confirma_e_a_manha_reaproveita_a_confirmacao(amb):
    amb.rodar("--noite", "AAPL")
    assert [x[0] for x in amb.pedidos_confirmacao] == ["AAPL"]  # confirmada a noite
    noite_vira_ontem(amb)
    assert amb.rodar("--manha", "--enviar", "AAPL") == 0
    assert len(amb.pedidos_confirmacao) == 1                   # de manha nao pergunta de novo
    assert amb.corretora.chamadas == [("comprar", "AAPL", 5, 184.0, 230.0)]


def test_noite_cancela_e_a_manha_nao_compra(amb):
    amb.confirmacoes["AAPL"] = "CANCEL"
    amb.rodar("--noite", "AAPL")
    x = linhas_por_acao(amb.pasta / "decisions_log_fase3_noite.csv")["AAPL"]
    assert x["order_status"] == "IGNORADA_CANCELADA_PELO_GESTOR"
    noite_vira_ontem(amb)
    amb.confirmacoes["AAPL"] = "CONFIRM"                       # nao deve ser perguntado de novo
    assert amb.rodar("--manha", "--enviar", "AAPL") == 0
    assert len(amb.pedidos_confirmacao) == 1 and amb.corretora.chamadas == []
    y = linhas_por_acao(amb.pasta / "decisions_log_fase3.csv")["AAPL"]
    assert y["order_status"] == "IGNORADA_CANCELADA_PELO_GESTOR"


def test_niveis_novos_pedem_confirmacao_nova(amb):
    amb.rodar("AAPL")
    assert len(amb.pedidos_confirmacao) == 1
    arquivo = sorted((amb.pasta / "resultados").glob(f"AAPL_{amb.hoje}_*.json"))[-1]
    pacote = json.loads(arquivo.read_text(encoding="utf-8"))
    pacote["confirmacao_gestor"]["alvo"] = 999.0               # confirmacao de outra ordem
    arquivo.write_text(json.dumps(pacote), encoding="utf-8")
    amb.rodar("AAPL")
    assert len(amb.pedidos_confirmacao) == 2


def test_alvo_do_trader_vale_quando_o_gestor_nao_da_alvo(amb):
    est = amb.cenarios["AMZN"]["estado"]
    est["trader_investment_plan"] = est["trader_investment_plan"].replace(
        "FINAL TRANSACTION PROPOSAL", "**Price Target**: 250.0\n\nFINAL TRANSACTION PROPOSAL")
    amb.extras["AMZN"] = None                                  # a pergunta extra nao traz nada
    amb.rodar("AMZN")
    p = json_da(amb, "AMZN")
    assert p["resumo"]["alvo"] == 250.0 and p["resumo"]["alvo_origem"] == "trader"
    x = ler_csv(amb.pasta / "decisions_log_fase3_ensaio.csv")[0]
    assert x["take_profit"] == "250.0" and x["target_source"] == "fluxo_oficial"


# ================================================ licao da autoavaliacao semanal
def _escrever_licao(pasta, valida_desde="2000-01-03"):
    destino = pasta / "memoria" / "licao_semanal.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(f"SEMANA: 2026-10-26 a 2026-10-30\nVALIDA_DESDE: {valida_desde}\n"
                       "IDIOMA: en\n---\n- Lesson A [Theme D].\n- Lesson B.\n", encoding="utf-8")


def test_sem_licao_o_bloco_e_so_ficha_e_painel(amb, capsys):
    amb.rodar("AAPL")
    assert "WEEKLY SELF-REVIEW" not in amb.blocos_por_analise[0][1]
    assert json_da(amb, "AAPL")["licao_semanal"] is None
    assert "nenhuma valendo hoje" in capsys.readouterr().out


def test_licao_vai_depois_da_ficha_e_do_painel_e_na_confirmacao(amb):
    _escrever_licao(amb.pasta)
    amb.rodar("AAPL")                                         # AAPL compra -> confirmacao
    bloco = amb.blocos_por_analise[0][1]
    assert bloco.index("ACADEMIC FRAMEWORK") < bloco.index("QUANTITATIVE PANEL FOR AAPL") \
        < bloco.index("WEEKLY SELF-REVIEW OF THIS TEAM")
    assert bloco.endswith("- Lesson B.")
    p = json_da(amb, "AAPL")
    assert p["licao_semanal"]["semana"] == "2026-10-26 a 2026-10-30"
    # a confirmacao do Gestor recebe a mesma licao usada na analise
    assert "WEEKLY SELF-REVIEW OF THIS TEAM" in dict(amb.pedidos_confirmacao)["AAPL"]
    # a contagem de temas da equipe nao conta o texto da licao (escrito no sabado)
    assert p["camada_academica"]["temas_citados"]["D"] == 0


def test_licao_que_ainda_nao_vale_nao_entra(amb):
    _escrever_licao(amb.pasta, valida_desde="2999-01-01")
    amb.rodar("AAPL")
    assert "WEEKLY SELF-REVIEW" not in amb.blocos_por_analise[0][1]


# ===================================================== rodada de domingo (01/11/2026)
def _dias(a, n):
    from datetime import date, timedelta
    return (date.fromisoformat(a.hoje) + timedelta(days=n)).isoformat()


def test_domingo_ajudantes(amb):
    m = amb.modulo
    assert m.e_domingo("2026-11-01") and not m.e_domingo("2026-11-02")
    assert not m.e_domingo("2026-10-31") and not m.e_domingo("lixo")
    assert m.data_da_licao("2026-11-01", "noite", {"--domingo"}) == "2026-11-02"
    assert m.data_da_licao("2026-11-01", "noite", set()) == "2026-11-01"
    assert m.data_da_licao("2026-11-02", "noite", {"--domingo"}) == "2026-11-02"
    assert m.data_da_licao("2026-11-01", "manha", {"--domingo"}) == "2026-11-01"


def test_domingo_sem_a_opcao_a_noite_continua_pulada(amb, monkeypatch, capsys):
    amb.corretora.pregao = False
    monkeypatch.setattr(amb.modulo, "e_domingo", lambda data: True)
    assert amb.rodar("--noite", "AAPL") == 0
    assert amb.propagates == [] and "Etapa da noite pulada" in capsys.readouterr().out


def test_domingo_opcao_fora_do_domingo_continua_pulada(amb, monkeypatch, capsys):
    amb.corretora.pregao = False
    monkeypatch.setattr(amb.modulo, "e_domingo", lambda data: False)
    assert amb.rodar("--noite", "--domingo", "AAPL") == 0
    assert amb.propagates == [] and "Etapa da noite pulada" in capsys.readouterr().out


def test_domingo_analisa_com_a_licao_da_semana_e_nao_envia(amb, monkeypatch, capsys):
    amb.corretora.pregao = False
    monkeypatch.setattr(amb.modulo, "e_domingo", lambda data: True)
    _escrever_licao(amb.pasta, valida_desde=_dias(amb, 1))      # vale a partir de "segunda"
    assert amb.rodar("--noite", "--domingo", "AAPL") == 0
    tela = capsys.readouterr().out
    assert "RODADA DE DOMINGO" in tela and amb.ids() == ["AAPL"]
    assert amb.corretora.chamadas == []
    p = json_da(amb, "AAPL")
    assert p["etapa"] == "noite" and p["data_analise"] == amb.hoje
    assert p["licao_semanal"]["valida_desde"] == _dias(amb, 1)
    assert amb.rodar("--noite", "--domingo", "--enviar", "AAPL") == 2   # a noite nunca envia


def test_noite_de_dia_util_nao_antecipa_a_licao(amb, monkeypatch, capsys):
    monkeypatch.setattr(amb.modulo, "e_domingo", lambda data: False)    # independe do dia real
    _escrever_licao(amb.pasta, valida_desde=_dias(amb, 1))
    assert amb.rodar("--noite", "--domingo", "AAPL") == 0           # dia de pregao: noite normal
    assert "RODADA DE DOMINGO" not in capsys.readouterr().out
    assert json_da(amb, "AAPL")["licao_semanal"] is None


def test_manha_de_segunda_usa_a_rodada_de_domingo(amb, capsys):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)                                  # a analise passa a ser de "domingo"
    amb.corretora.anterior = _dias(amb, -3)                # o pregao anterior foi "sexta"
    n = len(amb.propagates)
    capsys.readouterr()
    assert amb.rodar("--manha", "AAPL") == 0
    tela = capsys.readouterr().out
    assert len(amb.propagates) == n                        # reaproveitou a de domingo
    assert {x[1] for x in amb.noticias} == {_ontem(amb)}   # noticias so desde domingo
    assert "ou depois (ex.: rodada de domingo)" in tela


# ===================================================== noticias: Yahoo + Benzinga (03/11/2026)
def _noticias_de_mentira(amb, monkeypatch, yahoo_fora_de_manha=False):
    """Liga o fornecedor combinado REAL (noticias_alpaca) com Yahoo e Alpaca de mentira."""
    na = sys.modules["noticias_alpaca"]

    class Cliente:
        def get_news(self, pedido):
            campos = pedido.to_request_fields()
            return {"news": [{"headline": f"Benzinga sobre {campos['symbols']}",
                              "summary": "resumo", "source": "benzinga",
                              "created_at": f"{amb.hoje}T00:30:00Z",
                              "symbols": [campos["symbols"]]}]}

    def yahoo(ticker, inicio, fim):
        return f"## {ticker} News:\n\n### Yahoo sobre {ticker} (source: Reuters)\nresumo\n"

    def yahoo_fora(ticker, inicio, fim):
        from tradingagents.dataflows.errors import VendorUnavailableError
        raise VendorUnavailableError("Yahoo fora do ar")

    Grafo = amb.modulo.TradingAgentsGraph
    propagate = Grafo.propagate

    def propagate_com_noticias(self, ativo, data, asset_type="stock", portfolio=None):
        na.noticias_combinadas(ativo, _ontem(amb), data, yahoo=yahoo, cliente=Cliente())
        return propagate(self, ativo, data, asset_type, portfolio)

    def buscar(ativo, desde, ate):
        amb.noticias.append((ativo, desde, ate))
        return na.noticias_combinadas(ativo, desde, ate, cliente=Cliente(),
                                      yahoo=yahoo_fora if yahoo_fora_de_manha else yahoo)

    monkeypatch.setattr(Grafo, "propagate", propagate_com_noticias)
    monkeypatch.setattr(amb.modulo, "buscar_noticias", buscar)
    return na


def test_noite_registra_as_duas_fontes_de_noticias(amb, capsys, monkeypatch):
    _noticias_de_mentira(amb, monkeypatch)
    assert amb.rodar("--noite", "AAPL", "MSFT") == 0
    tela = capsys.readouterr().out
    assert amb.grafos[0].config["tool_vendors"]["get_news"] == "yfinance_alpaca"
    assert "Noticias da empresa: Yahoo Finance + Benzinga (API de noticias da Alpaca), versao N1" in tela
    assert "[noticias] AAPL" in tela and "Yahoo 1 noticia | Alpaca/Benzinga 1 noticia" in tela
    for ativo in ("AAPL", "MSFT"):
        n = json_da(amb, ativo)["noticias_empresa"]
        assert n["versao"] == "N1" and n["fornecedor"] == "yfinance_alpaca"
        assert [p["ativo"] for p in n["pedidos"]] == [ativo]               # so as da propria acao
        assert n["pedidos"][0]["alpaca"]["status"] == "ok"


def test_checagem_da_manha_registra_as_fontes_e_a_falha_do_yahoo(amb, capsys, monkeypatch):
    amb.rodar("--noite", "AAPL")
    noite_vira_ontem(amb)
    _noticias_de_mentira(amb, monkeypatch, yahoo_fora_de_manha=True)
    capsys.readouterr()
    assert amb.rodar("--manha", "AAPL") == 0
    tela = capsys.readouterr().out
    assert "Yahoo INDISPONIVEL (VendorUnavailableError: Yahoo fora do ar)" in tela
    usuario = amb.pedidos_checagem[-1][1]
    assert "Benzinga sobre AAPL" in usuario and "Yahoo Finance news is unavailable" in usuario
    arquivo = sorted((amb.pasta / "resultados").glob(f"AAPL_{_ontem(amb)}_*.json"))[-1]
    chk = json.loads(arquivo.read_text(encoding="utf-8"))["checagens"][amb.hoje]
    pedido = chk["noticias_empresa"]["pedidos"][0]
    assert pedido["yahoo"]["status"] == "indisponivel" and pedido["alpaca"]["artigos"] == 1

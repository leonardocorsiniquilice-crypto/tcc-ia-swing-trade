"""
FASE 3: a MESMA equipe de agentes da Fase 2 (TradingAgents v0.7.0 oficial) + a CAMADA
ACADEMICA, operando na conta Alpaca PAPER (simulacao) da Fase 3.

Camada academica (camada.py, painel.py, simulacao.py):
  - ficha academica (materiais/ficha_academica.md): 5 temas teoricos, no prompt dos 12 agentes;
  - painel quantitativo: numeros calculados pelo CODIGO para cada acao, no prompt dos 12;
  - simulacao de Monte Carlo da proposta do Trader (stop e alvo), para a equipe de risco
    e o Gestor;
  - confirmacao do Gestor (confirmacao.py): antes de QUALQUER compra nova, o Gestor ve a
    simulacao da ORDEM EXATA (stop e alvo definitivos) e confirma ou cancela.
Todo o resto (equipe, modelo, debates, US$ 1.000 por compra, stop e alvo obrigatorios,
noite + manha) e igual a Fase 2. Os agentes continuam decidindo sozinhos.

COMO USAR (no CMD, com o ambiente virtual ligado, dentro da pasta Fase 3):

    python verificar_tudo.py            confere chaves e conexoes (nao roda os agentes)
    python executar_fase3.py            ENSAIO: analisa as 7, mostra as ordens, NAO envia nada
    python executar_fase3.py --enviar   ENVIO: igual, mas envia as ordens na conta PAPER

    python executar_fase3.py TSLA NVDA  so estas acoes (em vez das 7)

Opcoes:
    --enviar      envia as ordens de verdade (conta PAPER)
    --refazer     analisa de novo mesmo que ja exista analise de hoje
    --forcar      ignora dois freios: "hoje nao e dia de pregao" e o contador local
                  de uso diario do Gemini
    --sem-pausa   nao espera entre uma acao e outra

REGRAS (detalhes em ordens.py):
    nota Buy / Overweight    -> compra US$ 1.000 em acoes inteiras (para baixo), SEMPRE
                                com stop-loss e preco-alvo (ordem "bracket")
    nota Hold                -> nada
    nota Underweight / Sell  -> fecha a posicao, se houver
    nota ilegivel (REVIEW)   -> nada
    faltou stop ou alvo      -> pergunta aos proprios agentes (niveis.py); se ainda
                                faltar, NAO compra
    toda compra nova         -> o Gestor ve a simulacao da ordem exata e CONFIRMA ou
                                CANCELA (confirmacao.py); sem resposta, NAO compra

Rode DEPOIS do fechamento do mercado americano, uma vez por dia util. Se rodar duas
vezes no mesmo dia, a segunda reaproveita as analises ja feitas (nao gasta Gemini).
Qualquer duvida = nenhuma ordem. A conta e sempre PAPER.
"""
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

PASTA = Path(__file__).resolve().parent

# Os agentes escrevem em ingles, com simbolos que o terminal do Windows as vezes
# nao sabe desenhar. Em vez de dar erro, o programa troca o simbolo por "?".
for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

import importlib.util  # noqa: E402
import os  # noqa: E402

from comum import (  # noqa: E402
    decimal_do_env,
    esconder_chaves,
    inteiro_do_env,
    lista_de_ativos,
    preparar_ambiente,
    vazia,
)

try:
    preparar_ambiente(PASTA)   # le o .env e prepara as pastas ANTES de importar o tradingagents
except ImportError as _erro:
    print("ERRO: o ambiente virtual nao esta ligado ou falta instalar o TradingAgents.")
    print(f"(detalhe: {_erro})")
    sys.exit(2)

try:
    import pytz  # noqa: E402
    import tradingagents  # noqa: E402
    from tradingagents.default_config import build_default_config  # noqa: E402
    from tradingagents.graph.trading_graph import TradingAgentsGraph as _GrafoOficial  # noqa: E402
    from tradingagents.portfolio import PortfolioContext, Position  # noqa: E402
except ImportError as _erro:
    print("ERRO: o TradingAgents nao esta instalado neste ambiente virtual.")
    print("Ligue o venv (veja o LEIA_ME.txt) e tente de novo.")
    print(f"(detalhe: {_erro})")
    sys.exit(2)

try:
    from corretora import Corretora  # noqa: E402
except ImportError as _erro:
    print("ERRO: falta instalar a biblioteca da Alpaca.")
    print("Com o ambiente virtual ligado, rode:  pip install alpaca-py")
    print(f"(detalhe: {_erro})")
    sys.exit(2)

from camada import (  # noqa: E402
    CAMADA_VERSAO,
    carregar_ficha,
    classe_grafo_academico,
    contagem_em_texto,
    contar_temas,
    criar_simulador,
    montar_bloco,
    somar_temas,
    temas_por_agente,
)
from checagem import buscar_noticias, checar, criar_chamador_checagem  # noqa: E402
from confirmacao import CANCELAR, CONFIRMAR, confirmar  # noqa: E402
from confirmacao import criar_chamador as criar_chamador_confirmacao  # noqa: E402
from decisao import extrair_decisao  # noqa: E402
from licao_semanal import bloco as bloco_licao  # noqa: E402
from licao_semanal import carregar as carregar_licao  # noqa: E402
from licao_semanal import registro as registro_licao  # noqa: E402
from medidor import ContadorLLM, UsoDiario, cota_diaria_esgotada  # noqa: E402
from niveis import completar_niveis, criar_chamador  # noqa: E402
from noticias_alpaca import VERSAO as NOTICIAS_VERSAO  # noqa: E402
from noticias_alpaca import consumir as consumir_noticias  # noqa: E402
from noticias_alpaca import registrar as registrar_noticias  # noqa: E402
from noticias_alpaca import resumo as resumo_noticias  # noqa: E402
from ordens import (  # noqa: E402
    VALOR_POSICAO_PADRAO,
    aplicar_plano,
    planejar_ordem,
    precisa_de_niveis,
)
from painel import (  # noqa: E402
    calcular_painel,
    carregar_precos_padrao,
    preparar_precos,
    resumo_para_log,
    texto_painel,
)
from registro import (  # noqa: E402
    CAMPOS_LOG,
    SCHEMA,
    buscar_analise_noite,
    buscar_analise_salva,
    gravar_log,
    salvar_json,
    secao_do_gestor,
)
from simulacao import semente_para, simular, texto_proposta  # noqa: E402
from simulacao import texto_final as resumo_simulacao  # noqa: E402

# O grafo oficial com a camada academica (camada.py). Mesmo nome da Fase 2 de proposito.
TradingAgentsGraph = classe_grafo_academico(_GrafoOficial)

IDIOMA_PADRAO = "Brazilian Portuguese"
CONDICAO_PADRAO = "C3_academico"
BIBLIOTECAS_CALCULO = ("statsmodels", "arch")
OPCOES = {"--enviar", "--refazer", "--forcar", "--sem-pausa", "--noite", "--manha", "--domingo"}


def e_domingo(data):
    """'2026-11-01' -> True. Rodada de domingo: so a etapa da noite, com --domingo."""
    from datetime import date
    try:
        return date.fromisoformat(str(data)).weekday() == 6
    except ValueError:
        return False


def data_da_licao(data, etapa, opcoes):
    """Na rodada de domingo a licao semanal vale como na segunda (o pregao a que ela serve)."""
    from datetime import date, timedelta
    if etapa == "noite" and "--domingo" in opcoes and e_domingo(data):
        return (date.fromisoformat(str(data)) + timedelta(days=1)).isoformat()
    return data

CHAVES_OBRIGATORIAS = ("GOOGLE_API_KEY", "ALPACA_API_KEY", "ALPACA_SECRET_KEY")
RELATORIOS_SALVOS = (
    "market_report", "sentiment_report", "news_report", "fundamentals_report",
    "investment_plan", "trader_investment_plan", "final_trade_decision", "final_rating",
    "investment_debate_state", "risk_debate_state",
)


# ---------------------------------------------------------------- utilitarios
def _hora_ny(momento):
    try:
        return momento.astimezone(pytz.timezone("America/New_York")).strftime("%d/%m %H:%M")
    except Exception:  # noqa: BLE001
        return str(momento)


def _erro_curto(erro, limite=600):
    return f"{type(erro).__name__}: {esconder_chaves(str(erro))[:limite]}"


def _dolar(valor):
    return f"US$ {valor:,.2f}" if valor else "NAO INFORMADO"


def _linha_log(**campos):
    linha = {campo: "" for campo in CAMPOS_LOG}
    linha.update(campos)
    return linha


def _agora_utc():
    return datetime.now(timezone.utc)


def _registrar_uso(r, quantidade):
    """Soma no contador diario do Gemini; um problema de disco nunca derruba a rodada."""
    try:
        r.usage.registrar(quantidade)
    except Exception as erro:  # noqa: BLE001
        print(f"   (aviso: nao consegui atualizar o contador de uso do Gemini: "
              f"{_erro_curto(erro, 120)})")


def _nome_livre(pasta, base):
    """'AAPL_2026-10-26_x.json'; se ja existir, 'AAPL_2026-10-26_x_2.json' (nunca sobrescreve)."""
    candidato, n = base, 1
    while (pasta / candidato).exists():
        n += 1
        candidato = f"{base[:-5]}_{n}.json"
    return candidato


class Batimento:
    """Mostra um sinal de vida a cada minuto enquanto os agentes trabalham."""

    def __init__(self, contador, intervalo=60):
        self.contador, self.intervalo = contador, intervalo
        self._fim = threading.Event()
        self._fio = None
        self._inicio = 0.0

    def __enter__(self):
        self._inicio = time.time()
        self._fio = threading.Thread(target=self._rodar, daemon=True)
        self._fio.start()
        return self

    def _rodar(self):
        while not self._fim.wait(self.intervalo):
            minutos = int((time.time() - self._inicio) / 60)
            print(f"   ... {minutos} min | {self.contador.chamadas} chamadas ao Gemini "
                  "ate agora (e normal demorar)", flush=True)

    def __exit__(self, *args):
        self._fim.set()
        if self._fio is not None:
            self._fio.join(timeout=2)


def ler_argumentos(argv):
    """-> (opcoes, nomes_de_acoes, opcoes_desconhecidas)"""
    opcoes, nomes, estranhas = set(), [], []
    for a in argv:
        if not a.startswith("-"):
            nomes.append(a)
        elif a.lower() in OPCOES:
            opcoes.add(a.lower())
        else:
            estranhas.append(a)
    return opcoes, nomes, estranhas


# ------------------------------------------------------------- verificacoes
def checar_conta(conta, enviar, esperada):
    """
    Trava de seguranca da conta. Devolve (pode_continuar, mensagens).
    - numero diferente do esperado: para (mesmo em ensaio);
    - esperado vazio: so aviso no ensaio, e PARA se for --enviar;
    - conta bloqueada/inativa: aviso no ensaio, PARA se for --enviar.
    """
    mensagens, ok = [], True
    if esperada and esperada != conta["numero"]:
        mensagens += [
            "PARE: esta NAO e a conta esperada.",
            f"  Conta das chaves do .env : {conta['numero']}",
            f"  ALPACA_CONTA_ESPERADA    : {esperada}",
            "Provavelmente as chaves no .env sao de outra conta (outra fase).",
        ]
        ok = False
    elif not esperada:
        if enviar:
            mensagens += [
                "PARE: para usar --enviar, preencha ALPACA_CONTA_ESPERADA no .env com o "
                f"numero {conta['numero']} depois de conferir no site da Alpaca que ele e o "
                "da conta da Fase 3."]
            ok = False
        else:
            mensagens.append(
                "AVISO: ALPACA_CONTA_ESPERADA esta vazio no .env. Confira no site da Alpaca "
                f"se {conta['numero']} e a conta da Fase 3 e copie o numero para essa linha.")
    if conta["bloqueada"] or conta["status"].upper() != "ACTIVE":
        mensagens.append(f"AVISO: a conta aparece como bloqueada ou nao ativa "
                         f"(status {conta['status']}).")
        if enviar:
            ok = False
    return ok, mensagens


def niveis_ja_obtidos(resumo, pacote):
    """
    Stop e alvo disponiveis: os da equipe (fluxo oficial) e, se faltarem, os que uma
    pergunta extra anterior (mesmo dia) ja tinha trazido. -> (stop, alvo, fonte_stop, fonte_alvo)
    """
    salvos = (pacote or {}).get("niveis") or {}

    def escolher(chave_resumo, chave_salvo, chave_fonte):
        if resumo.get(chave_resumo) is not None:
            return resumo[chave_resumo], "fluxo_oficial"
        valor = salvos.get(chave_salvo)
        if salvos.get(chave_fonte) == "pedido_extra" and isinstance(valor, (int, float)) \
                and not isinstance(valor, bool) and valor > 0:
            return float(valor), "pedido_extra"
        return None, ""

    stop, fonte_stop = escolher("stop", "stop", "stop_fonte")
    alvo, fonte_alvo = escolher("alvo", "alvo", "alvo_fonte")
    return stop, alvo, fonte_stop, fonte_alvo


# ------------------------------------------------------------------ analise
def rodar_analise(r, ativo):
    """
    Roda a equipe para uma acao, com novas tentativas.
    Devolve (estado, nota, erro_texto, cota_do_dia_esgotada, uso_llm).
    """
    inicio_geral = r.contador.foto()
    ultimo_erro = ""
    for tentativa in range(1, r.tentativas + 1):
        antes = r.contador.foto()
        try:
            with Batimento(r.contador):
                estado, nota = r.ta.propagate(ativo, r.data, portfolio=r.carteira)
        except Exception as erro:  # noqa: BLE001
            _registrar_uso(r, ContadorLLM.diferenca(r.contador.foto(), antes)["chamadas"])
            ultimo_erro = _erro_curto(erro)
            if cota_diaria_esgotada(erro):
                return None, None, ultimo_erro, True, \
                    ContadorLLM.diferenca(r.contador.foto(), inicio_geral)
            print(f"   Falha na tentativa {tentativa} de {r.tentativas}: {ultimo_erro[:300]}")
            if tentativa < r.tentativas:
                print(f"   Esperando {r.espera:g} s e tentando de novo...")
                time.sleep(r.espera)
            continue
        _registrar_uso(r, ContadorLLM.diferenca(r.contador.foto(), antes)["chamadas"])
        return estado, nota, "", False, ContadorLLM.diferenca(r.contador.foto(), inicio_geral)
    return None, None, ultimo_erro, False, ContadorLLM.diferenca(r.contador.foto(), inicio_geral)


def _chamador_extra(r):
    """Cria (so na hora de usar) o chamador da pergunta extra de stop/alvo."""
    guardado = {}

    def chamar(mensagens):
        if "fn" not in guardado:
            guardado["fn"] = criar_chamador(r.ta.quick_thinking_llm)
        return guardado["fn"](mensagens)
    return chamar


def _chamador_confirmacao(r):
    """Cria (so na hora de usar) o chamador da confirmacao do Gestor."""
    guardado = {}

    def chamar(mensagens):
        if "fn" not in guardado:
            llm = getattr(r.ta, "deep_thinking_llm", None) or r.ta.quick_thinking_llm
            guardado["fn"] = criar_chamador_confirmacao(llm)
        return guardado["fn"](mensagens)
    return chamar


def _chamador_checagem(r):
    """Cria (so na hora de usar) o chamador da checagem da manha."""
    guardado = {}

    def chamar(mensagens):
        if "fn" not in guardado:
            guardado["fn"] = criar_chamador_checagem(r.ta.quick_thinking_llm)
        return guardado["fn"](mensagens)
    return chamar


# ---------------------------------------------------------- camada academica
def _painel_para_json(p):
    """O painel sem a tabela de precos (que nao vai para o JSON)."""
    return {k: v for k, v in (p or {}).items() if k != "precos"}


def preparar_camada(r, ativo, posicoes):
    """
    Calcula o painel quantitativo da acao e entrega ao grafo a camada academica (ficha +
    painel + simulador da proposta do Trader). Nunca levanta excecao: se o painel falhar,
    os agentes recebem a ficha e o aviso de painel indisponivel.
    """
    datas_compra = {}
    for simbolo in posicoes:
        try:
            datas_compra[simbolo] = r.corretora.data_ultima_compra(simbolo)
        except Exception:  # noqa: BLE001
            datas_compra[simbolo] = None
    semente = semente_para(ativo, r.data)
    print("Camada academica: calculando o painel quantitativo (precos do Yahoo, modelo de "
          "Hamilton, Monte Carlo)...")
    try:
        p = calcular_painel(ativo, r.data, posicoes=posicoes, datas_compra=datas_compra,
                            simular_risco=lambda df: simular(df, semente=semente))
        texto = texto_painel(p)
    except Exception as erro:  # noqa: BLE001
        p = {"ativo": ativo, "data": r.data, "erros": {"painel": _erro_curto(erro, 200)},
             "precos": None}
        texto = (f"QUANTITATIVE PANEL FOR {ativo}: unavailable today (the calculation "
                 "failed). Do not guess its values.")
    if p.get("precos") is not None:
        r.precos[ativo] = p["precos"]
    simulador = None
    if p.get("precos") is not None:
        simulador = criar_simulador(p["precos"], ativo, r.data, simular, texto_proposta,
                                    semente)
    bloco = montar_bloco(r.ficha["texto"], texto)
    if getattr(r, "licao", None):
        bloco = f"{bloco}\n\n{bloco_licao(r.licao)}"     # autoavaliacao semanal (se houver)
    r.ta.preparar_camada(bloco, simulador)
    falhas = sorted((p.get("erros") or {}).keys())
    print("   painel pronto" + (f" (indisponivel hoje: {', '.join(falhas)})" if falhas else
                                " (todas as linhas calculadas)"))
    return {"painel": p, "painel_texto": texto, "semente": semente}


def _arred(valor, casas=4):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return ""
    return round(valor, casas)


def campos_academicos(pacote, sim_final):
    """Colunas da Fase 3 no CSV: versao da ficha, temas citados, painel e simulacoes."""
    camada = (pacote or {}).get("camada_academica") or {}
    painel = camada.get("painel") or {}
    sim_t = camada.get("simulacao_trader") or {}
    sim_f = sim_final or {}
    temas = camada.get("temas_citados")
    campos = {
        "academic_version": camada.get("ficha_versao", ""),
        "academic_sha": camada.get("ficha_sha", ""),
        "theme_tags": contagem_em_texto(temas) if isinstance(temas, dict) else "",
        "trader_sim_stop_prob": _arred(sim_t.get("prob_stop"), 3),
        "trader_sim_var95": _arred(sim_t.get("var95"), 1),
        "final_sim_stop_prob": _arred(sim_f.get("prob_stop"), 3),
        "final_sim_target_prob": _arred(sim_f.get("prob_alvo"), 3),
        "final_sim_var95": _arred(sim_f.get("var95"), 1),
        "final_sim_mean": _arred(sim_f.get("resultado_medio"), 1),
    }
    if painel:
        campos.update(resumo_para_log(painel))
    return campos


def precos_para_simulacao(r, ativo):
    """Precos da acao para a simulacao final (os do painel; se nao houver, carrega)."""
    if ativo in r.precos:
        return r.precos[ativo]
    try:
        r.precos[ativo] = preparar_precos(carregar_precos_padrao(ativo, r.data))
    except Exception:  # noqa: BLE001
        return None
    return r.precos[ativo]


def contexto_academico(r, pacote):
    """
    Ficha + painel da analise (+ a licao semanal usada nela, se houve) para a checagem da
    manha, a pergunta extra e a confirmacao do Gestor.
    """
    painel_txt = ((pacote or {}).get("camada_academica") or {}).get("painel_texto") or \
        "QUANTITATIVE PANEL: not available for this analysis."
    texto = montar_bloco(r.ficha["texto"], painel_txt)
    licao = (pacote or {}).get("licao_semanal")
    return f"{texto}\n\n{bloco_licao(licao)}" if licao else texto


def simular_ordem(r, ativo, stop, alvo):
    """Simulacao da ORDEM EXATA (stop e alvo definitivos). None se nao der para simular."""
    precos = precos_para_simulacao(r, ativo)
    if precos is None:
        print("   (simulacao da ordem indisponivel: sem precos)")
        return None
    try:
        return simular(precos, stop=stop, alvo=alvo, semente=semente_para(ativo, r.data))
    except Exception as erro:  # noqa: BLE001
        print(f"   (simulacao da ordem indisponivel: {_erro_curto(erro, 120)})")
        return None


def obter_confirmacao(r, ativo, caminho_json, pacote, preco_ref, stop, alvo, sim):
    """
    Confirmacao do Gestor para a compra (confirmacao.py). Reaproveita a resposta ja dada
    para os MESMOS stop e alvo (ex.: a da noite, na etapa da manha). -> (registro, chamadas)
    """
    salva = pacote.get("confirmacao_gestor") or {}
    if salva.get("decisao") in (CONFIRMAR, CANCELAR) and salva.get("stop") == stop \
            and salva.get("alvo") == alvo:
        print(f"Confirmacao do Gestor: ja dada ({salva['decisao']}) para este stop e alvo: "
              "reaproveitando.")
        return salva, 0
    gasto = 0
    if r.cota_acabou or (r.usage.esgotado() and not r.forcar):
        conf = {"decisao": None, "motivo": "", "chamou": False,
                "nota": "confirmacao pulada: limite diario do Gemini"}
    else:
        print("Antes de comprar: o Gestor ve a simulacao da ordem exata e confirma ou "
              "cancela (1 chamada extra ao mesmo modelo)...")
        antes = r.contador.foto()
        try:
            conf = confirmar(ativo, preco_ref, pacote.get("relatorios") or {}, stop, alvo, sim,
                             _chamador_confirmacao(r),
                             contexto_academico=contexto_academico(r, pacote))
        except Exception as erro:  # noqa: BLE001
            conf = {"decisao": None, "motivo": "", "chamou": True,
                    "nota": f"confirmacao falhou: {type(erro).__name__}"}
        gasto = ContadorLLM.diferenca(r.contador.foto(), antes)["chamadas"]
        _registrar_uso(r, gasto)
    registro = {"stop": stop, "alvo": alvo, "preco_ref": preco_ref, **conf,
                "temas": contar_temas(conf.get("motivo", "")), "chamadas": gasto,
                "quando": _agora_utc().isoformat(), "camada_versao": CAMADA_VERSAO}
    pacote["confirmacao_gestor"] = registro
    try:
        salvar_json(caminho_json, pacote)
    except Exception as erro:  # noqa: BLE001
        print(f"   AVISO: nao consegui salvar a confirmacao: {_erro_curto(erro, 120)}")
    return registro, gasto


def plano_sem_confirmacao(plano, conf):
    """O plano de compra transformado em 'nao comprar' (o Gestor cancelou ou nao respondeu)."""
    motivo_gestor = (conf.get("motivo") or "").strip()
    if conf.get("decisao") == CANCELAR:
        status = "IGNORADA_CANCELADA_PELO_GESTOR"
        motivo = ("O Gestor CANCELOU a compra depois de ver a simulacao da ordem exata"
                  + (f": {motivo_gestor[:300]}" if motivo_gestor else "."))
    else:
        status = "IGNORADA_SEM_CONFIRMACAO"
        motivo = (f"Sem confirmacao do Gestor ({conf.get('nota') or 'sem resposta'}). "
                  "Sem confirmacao nao compro.")
    return dict(plano, executar=False, classe=None, status=status, motivo=motivo)


# ------------------------------------------------------------- uma acao
def processar(r, ativo, indice, total):
    """Analisa (ou reaproveita), decide e opera UMA acao. Nunca levanta excecao."""
    print("\n" + "=" * 62)
    print(f"[{indice}/{total}] {ativo}")
    print("=" * 62)
    res = {"ativo": ativo, "nota": "", "acao": "", "status": "NAO_PROCESSADA", "qty": 0,
           "stop": None, "alvo": None, "rr": None, "reutilizada": False, "analise_nova": False,
           "falha": False, "preco": None}

    def linha_basica(**extras):
        base = dict(run_id=r.run_id, timestamp=_agora_utc().isoformat(), symbol=ativo,
                    model=r.modelo, condition=r.condicao, provider="google", mode=r.modo,
                    analysis_date=r.data, account_number=r.conta["numero"],
                    tradingagents_version=tradingagents.__version__)
        base.update(extras)
        return _linha_log(**base)

    def gravar(linha):
        try:
            gravar_log(r.caminho_log, linha)
            return True
        except Exception as erro:  # noqa: BLE001
            print(f"   AVISO: nao consegui gravar no CSV ({_erro_curto(erro, 200)}). "
                  "Se ele estiver aberto no Excel, feche. A linha fica salva no arquivo "
                  "de auditoria (.json).")
            return False

    # ------------------------------------------------ 1. decisao
    # etapa "noite"/"unica": analise nova (ou a ja feita hoje);
    # etapa "manha": decisao da noite + checagem rapida; se houver fato novo, analise nova.
    estado_uso = {"minutos": 0.0, "uso": {"chamadas": 0}, "checagem": 0}
    info = {"stage": r.etapa.upper(), "morning_check": "", "check_reason": "",
            "night_rating": ""}

    def serve(pacote):
        # analise feita com outra versao da ficha academica NAO e reaproveitada
        return (pacote is not None and pacote.get("modelo") == r.modelo
                and pacote.get("idioma", "English") == r.idioma
                and pacote.get("ficha_sha") == r.ficha["sha"])

    def analisar_agora(etapa, extras=None):
        """Roda a equipe completa agora. -> (caminho, pacote) ou None (res ja atualizado)."""
        if r.cota_acabou or (r.usage.esgotado() and not r.forcar):
            motivo = ("o limite diario do Gemini ja foi atingido" if r.cota_acabou else
                      f"o contador local marca {r.usage.chamadas_hoje()} chamadas hoje "
                      f"(limite configurado {r.usage.limite})")
            print(f"NAO ANALISADA: {motivo}. Tente de novo depois da meia-noite do horario "
                  "do Pacifico (EUA), ou use --forcar se o contador estiver errado.")
            res.update(status="NAO_ANALISADA_COTA_DO_DIA", falha=True)
            gravar(linha_basica(order_status="SEM_DECISAO_VALIDA: COTA_DO_DIA", **info))
            return None
        try:
            conta_a = r.corretora.conta()
            posicoes_a = r.corretora.posicoes()
        except Exception as erro:  # noqa: BLE001
            print(f"NAO CONSEGUI LER A CONTA ALPACA: {_erro_curto(erro)}")
            res.update(status="ERRO_LEITURA_CONTA", falha=True)
            return None
        if conta_a["numero"] != r.conta["numero"]:
            print("PARE: o numero da conta mudou durante a rodada. Nenhuma ordem enviada.")
            r.parar = True
            res.update(status="CONTA_MUDOU", falha=True)
            return None
        r.carteira = PortfolioContext(
            cash=conta_a["caixa"], currency="USD",
            positions=[Position(ticker=s, quantity=p["qty"], average_price=p["preco_medio"])
                       for s, p in posicoes_a.items()])
        camada_info = preparar_camada(r, ativo, posicoes_a)

        print("Rodando a equipe de agentes (4 analistas, debate Bull/Bear, Trader, "
              "debate de risco e Gestor) com a camada academica. Pode levar varios "
              "minutos; nao feche a janela.")
        consumir_noticias(ativo)          # descarta registros de noticias antigos desta acao
        inicio = time.time()
        estado, nota, erro_txt, cota, uso = rodar_analise(r, ativo)
        minutos = (time.time() - inicio) / 60
        noticias_usadas = resumo_noticias(consumir_noticias(ativo))
        r.total_chamadas += uso["chamadas"]
        estado_uso.update(minutos=minutos, uso=uso)

        if estado is None:
            if cota:
                r.cota_acabou = True
                print("\nO LIMITE DIARIO DO GEMINI ACABOU. As proximas acoes novas serao puladas.")
            print(f"NAO CONSEGUI TERMINAR A ANALISE de {ativo}. Nenhuma ordem enviada.")
            res.update(status="SEM_DECISAO_VALIDA", falha=True)
            gravar(linha_basica(order_status="SEM_DECISAO_VALIDA: "
                                + (erro_txt.split(":")[0] or "ERRO"),
                                minutes=round(minutos, 1),
                                llm_calls=uso["chamadas"] + estado_uso["checagem"], **info))
            salvar_json(r.pasta_resultados / _nome_livre(
                            r.pasta_resultados, f"{ativo}_{r.data}_{r.run_id}_erro.json"),
                        {"schema": SCHEMA, "status_analise": "erro", "ativo": ativo,
                         "data_analise": r.data, "run_id": r.run_id, "modelo": r.modelo,
                         "etapa": etapa, "erro": erro_txt, "uso_llm": uso})
            return None

        res["analise_nova"] = True
        resumo_novo = extrair_decisao(estado, nota)
        try:
            pasta_relatorio = str(r.ta.save_reports(estado, ativo))
        except Exception as erro:  # noqa: BLE001  (relatorio em paginas e extra)
            pasta_relatorio = f"(nao consegui gerar: {_erro_curto(erro, 120)})"
        caminho = r.pasta_resultados / _nome_livre(
            r.pasta_resultados, f"{ativo}_{r.data}_{r.run_id}.json")
        relatorios_novos = {k: estado.get(k) for k in RELATORIOS_SALVOS}
        camada_ta = getattr(r.ta, "camada", None) or {}
        temas_agentes = temas_por_agente(relatorios_novos)
        pacote_novo = {
            "schema": SCHEMA, "status_analise": "ok", "etapa": etapa,
            "tradingagents_versao": tradingagents.__version__,
            "ativo": ativo, "data_analise": r.data, "run_id": r.run_id,
            "criado_em": _agora_utc().isoformat(), "modelo": r.modelo, "provider": "google",
            "idioma": r.idioma,
            "condicao": r.condicao, "minutos": round(minutos, 1), "uso_llm": uso,
            "conta_numero": r.conta["numero"],
            "carteira_enviada_aos_agentes": r.carteira.render(ativo),
            "ficha_versao": r.ficha["versao"], "ficha_sha": r.ficha["sha"],
            "camada_academica": {
                "ficha_versao": r.ficha["versao"], "ficha_sha": r.ficha["sha"],
                "camada_versao": CAMADA_VERSAO,
                "painel": _painel_para_json(camada_info["painel"]),
                "painel_texto": camada_info["painel_texto"],
                "semente": camada_info["semente"],
                "simulacao_trader": camada_ta.get("simulacao"),
                "simulacao_trader_texto": camada_ta.get("simulacao_texto"),
                "temas_citados": somar_temas(temas_agentes),
                "temas_por_agente": temas_agentes,
            },
            "resumo": resumo_novo,
            "licao_semanal": registro_licao(getattr(r, "licao", None)),
            "relatorios": relatorios_novos,
            "pasta_relatorios": pasta_relatorio, "niveis": None, "execucoes": [],
            "noticias_empresa": noticias_usadas,
        }
        pacote_novo.update(extras or {})
        salvar_json(caminho, pacote_novo)   # a analise (cara) fica salva antes de qualquer ordem
        return caminho, pacote_novo

    def fazer_checagem(noite):
        preco_noite = noite.get("preco_ref_noite")
        try:
            preco_agora, momento = r.corretora.preco_recente(ativo)
        except Exception:  # noqa: BLE001
            preco_agora, momento = None, None
        print("Checagem da manha: lendo as noticias desde a analise da noite...")
        consumir_noticias(ativo)
        noticias = buscar_noticias(ativo, noite["data_analise"], r.data)
        noticias_usadas = resumo_noticias(consumir_noticias(ativo))
        antes = r.contador.foto()
        chk = checar(ativo, noite, noticias, preco_noite, preco_agora,
                     _hora_ny(momento) + " NY" if momento else "", _chamador_checagem(r),
                     r.gatilho, contexto_academico=contexto_academico(r, noite))
        gasto = ContadorLLM.diferenca(r.contador.foto(), antes)["chamadas"]
        _registrar_uso(r, gasto)
        r.total_chamadas += gasto
        estado_uso["checagem"] += gasto
        chk["resultado"] = ("sem_fato_relevante" if chk["relevante"] is False else
                            "fato_relevante" if chk["relevante"] else "checagem_falhou")
        chk.update(quando=_agora_utc().isoformat(), chamadas=gasto,
                   preco_noite=preco_noite, preco_agora=preco_agora,
                   noticias_empresa=noticias_usadas)
        return chk

    def decidir_manha():
        # a) a equipe ja reanalisou esta acao hoje de manha?
        if not r.refazer:
            cam, pac = buscar_analise_salva(r.pasta_resultados, ativo, r.data, ("manha",))
            if serve(pac):
                chk = pac.get("checagem") or {}
                info.update(morning_check=chk.get("resultado", ""),
                            check_reason=chk.get("motivo", ""),
                            night_rating=chk.get("nota_noite", ""))
                res["reutilizada"] = True
                print(f"A reanalise desta manha ja existe ({cam.name}): reaproveitando.")
                return cam, pac
        # b) a analise da noite (pregao anterior)
        cam_n, noite = buscar_analise_noite(r.pasta_resultados, ativo, r.data, r.pregao_anterior)
        if not serve(noite):
            cam_n, noite = None, None
        if noite is None:
            chk = {"resultado": "sem_analise_noite", "relevante": None, "nota_noite": "",
                   "motivo": "nao ha analise da noite do pregao anterior "
                             f"({r.pregao_anterior or 'desconhecido'})"}
        else:
            info["night_rating"] = noite["resumo"]["nota"]
            checagens = noite.setdefault("checagens", {})
            if checagens.get(r.data) and not r.refazer:
                chk = checagens[r.data]
                print("A checagem desta manha ja foi feita: reaproveitando.")
            elif r.cota_acabou or (r.usage.esgotado() and not r.forcar):
                chk = {"resultado": "checagem_falhou", "relevante": None,
                       "motivo": "checagem pulada: limite diario do Gemini"}
            else:
                chk = fazer_checagem(noite)
                checagens[r.data] = chk
                salvar_json(cam_n, noite)
            chk["nota_noite"] = noite["resumo"]["nota"]
        info.update(morning_check=chk["resultado"], check_reason=chk.get("motivo", ""))
        textos = {"sem_fato_relevante": "nada novo relevante -> vale a decisao da noite",
                  "fato_relevante": "FATO NOVO RELEVANTE -> a equipe vai analisar de novo",
                  "checagem_falhou": "nao deu para checar -> a equipe vai analisar de novo",
                  "sem_analise_noite": "sem analise da noite -> a equipe vai analisar agora"}
        print(f"Checagem da manha: {textos[chk['resultado']]}")
        if chk.get("motivo"):
            print(f"   Motivo: {chk['motivo'][:400]}")
        if chk["resultado"] == "sem_fato_relevante":
            res["reutilizada"] = True
            return cam_n, noite
        return analisar_agora("manha", {"checagem": chk,
                                        "origem_noite": cam_n.name if cam_n else ""})

    caminho_json, pacote = None, None
    if r.etapa == "manha":
        obtido = decidir_manha()
        if obtido is None:
            return res
        caminho_json, pacote = obtido
    else:
        if not r.refazer:
            etapas = ("noite",) if r.etapa == "noite" else ("noite", "unica")
            caminho_json, pacote = buscar_analise_salva(r.pasta_resultados, ativo, r.data,
                                                        etapas)
            if not serve(pacote):
                caminho_json, pacote = None, None
        if pacote is not None:
            res["reutilizada"] = True
            print(f"Analise de hoje ja existe ({caminho_json.name}): reaproveitando. "
                  "Use --refazer para analisar de novo.")
        else:
            obtido = analisar_agora(r.etapa)
            if obtido is None:
                return res
            caminho_json, pacote = obtido

    pacote.setdefault("execucoes", [])
    resumo, relatorios = pacote["resumo"], pacote["relatorios"]
    minutos, uso_analise = estado_uso["minutos"], estado_uso["uso"]
    res["nota"] = resumo["nota"]
    texto_final = relatorios.get("final_trade_decision") or ""

    # ------------------------------------------------ 2. conta agora (os agentes demoram)
    try:
        conta2 = r.corretora.conta()
        posicoes2 = r.corretora.posicoes()
        ordens2 = r.corretora.ordens_abertas(ativo)
    except Exception as erro:  # noqa: BLE001
        print(f"NAO CONSEGUI LER A CONTA DEPOIS DA ANALISE: {_erro_curto(erro)}")
        print("Nenhuma ordem enviada. A analise esta salva e sera reaproveitada na proxima vez.")
        res.update(status="ERRO_LEITURA_CONTA", falha=True)
        return res
    if conta2["numero"] != r.conta["numero"]:
        print("PARE: o numero da conta mudou durante a rodada. Nenhuma ordem enviada.")
        r.parar = True
        res.update(status="CONTA_MUDOU", falha=True)
        return res

    qtd_posicao = posicoes2.get(ativo, {}).get("qty", 0.0)
    try:
        preco_ref = r.corretora.ultimo_preco(ativo)
    except Exception as erro:  # noqa: BLE001
        print(f"(Nao consegui o preco de referencia: {_erro_curto(erro, 200)})")
        preco_ref = None
    res["preco"] = preco_ref
    if r.etapa in ("noite", "unica") and pacote.get("data_analise") == r.data and preco_ref:
        pacote["preco_ref_noite"] = preco_ref     # base da variacao checada de manha

    # ------------------------------------------------ 3. stop e alvo obrigatorios
    stop, alvo, fonte_stop, fonte_alvo = niveis_ja_obtidos(resumo, pacote)
    decisao = dict(resumo, stop=stop, alvo=alvo)
    chamadas_extra = 0
    niveis_nota = ""
    if precisa_de_niveis(decisao, qtd_posicao, len(ordens2), preco_ref):
        if r.cota_acabou or (r.usage.esgotado() and not r.forcar):
            niveis_nota = "pergunta extra pulada: limite diario do Gemini"
            print(f"Faltam stop/alvo, mas {niveis_nota}.")
        else:
            faltam = " e ".join(n for n, v in (("stop", stop), ("alvo", alvo)) if v is None)
            print(f"A equipe quer comprar, mas nao informou {faltam}. Perguntando "
                  "aos agentes (1 chamada extra ao mesmo modelo)...")
            antes = r.contador.foto()
            try:
                extra = completar_niveis(ativo, preco_ref, relatorios, stop, alvo,
                                         _chamador_extra(r),
                                         contexto_academico=contexto_academico(r, pacote))
            except Exception as erro:  # noqa: BLE001
                extra = {"stop": stop, "alvo": alvo, "stop_fonte": fonte_stop,
                         "alvo_fonte": fonte_alvo, "chamou": True,
                         "nota": f"pedido extra falhou: {type(erro).__name__}"}
            gasto = ContadorLLM.diferenca(r.contador.foto(), antes)
            chamadas_extra = gasto["chamadas"]
            _registrar_uso(r, chamadas_extra)
            # niveis que ja tinham vindo de um pedido extra anterior continuam "pedido_extra"
            if extra["stop_fonte"] == "fluxo_oficial" and resumo["stop"] is None:
                extra["stop_fonte"] = "pedido_extra"
            if extra["alvo_fonte"] == "fluxo_oficial" and resumo["alvo"] is None:
                extra["alvo_fonte"] = "pedido_extra"
            stop, alvo = extra["stop"], extra["alvo"]
            fonte_stop, fonte_alvo = extra["stop_fonte"], extra["alvo_fonte"]
            niveis_nota = extra["nota"]
            decisao = dict(resumo, stop=stop, alvo=alvo)
            pacote["niveis"] = {"stop": stop, "alvo": alvo, "stop_fonte": fonte_stop,
                                "alvo_fonte": fonte_alvo, "nota": niveis_nota,
                                "chamadas": chamadas_extra,
                                "quando": _agora_utc().isoformat()}
            salvar_json(caminho_json, pacote)
            print(f"   {niveis_nota}.")

    # ------------------------------------------------ 4. plano, simulacao da ordem e confirmacao
    caixa_livre = conta2["caixa"] - r.comprometido
    plano = planejar_ordem(decisao, qtd_posicao, len(ordens2), preco_ref,
                           r.valor_posicao, caixa_livre, r.arredondar)
    sim_final, confirmacao, chamadas_confirmacao = None, None, 0
    if plano["acao"] == "BUY" and plano["executar"]:
        # a compra vai sair: simula a ORDEM EXATA e o Gestor confirma ou cancela
        sim_final = simular_ordem(r, ativo, stop, alvo)
        if sim_final is not None:
            pacote["simulacao_final"] = sim_final
            print(f"Simulacao      : {resumo_simulacao(sim_final)} (5 pregoes, por US$ 1.000)")
        confirmacao, chamadas_confirmacao = obter_confirmacao(
            r, ativo, caminho_json, pacote, preco_ref, stop, alvo, sim_final)
        print(f"Confirmacao    : {confirmacao.get('nota') or '-'}")
        if confirmacao.get("motivo"):
            print(f"   Motivo: {confirmacao['motivo'][:500]}")
        if confirmacao.get("decisao") != CONFIRMAR:
            plano = plano_sem_confirmacao(plano, confirmacao)
    status, ordem_id, qtd_enviada = aplicar_plano(r.corretora, ativo, plano, r.enviar)
    if r.etapa == "noite" and status == "ENSAIO_NAO_ENVIADA":
        status = "NOITE_PLANEJADA"          # sera confirmada (ou nao) de manha
    if plano["acao"] == "BUY" and plano["executar"] and status in (
            "ENVIADA", "ENSAIO_NAO_ENVIADA", "NOITE_PLANEJADA"):
        r.comprometido += plano["qty"] * (preco_ref or 0)

    # nota ilegivel nao e uma decisao: nem Hold, nem nada
    acao_final = "" if plano["status"] == "IGNORADA_NOTA_ILEGIVEL" else plano["acao"]
    res.update(acao=acao_final, status=status, qty=plano["qty"] if plano["executar"] else 0,
               stop=stop, alvo=alvo, rr=plano["risco_retorno"])
    if status.startswith("ERRO_AO_ENVIAR"):
        res["falha"] = True

    # ------------------------------------------------ 5. registro
    r.total_chamadas += chamadas_extra + chamadas_confirmacao
    chamadas_total = (uso_analise["chamadas"] + chamadas_extra + chamadas_confirmacao
                      + estado_uso["checagem"])
    linha = linha_basica(
        action=acao_final, ref_price=round(preco_ref, 2) if preco_ref else "",
        stop_loss=stop or "", take_profit=alvo or "", qty_ordered=qtd_enviada,
        reasoning=secao_do_gestor(texto_final, "Executive Summary"),
        analysis=secao_do_gestor(texto_final, "Investment Thesis"),
        qty_before=qtd_posicao, order_status=status, order_id=ordem_id,
        rating=resumo["nota"], trader_action=resumo["acao_trader"] or "",
        time_horizon=resumo["prazo"] or "",
        risk_reward=plano["risco_retorno"] if plano["risco_retorno"] is not None else "",
        stop_source=fonte_stop, target_source=fonte_alvo,
        open_orders_before=len(ordens2), analysis_reused=res["reutilizada"],
        llm_calls=chamadas_total,
        tokens_in=uso_analise.get("tokens_entrada", 0),
        tokens_out=uso_analise.get("tokens_saida", 0),
        minutes=round(minutos, 1), audit_file=caminho_json.name, **info,
        **campos_academicos(pacote, sim_final))
    gravou = gravar(linha)
    if not gravou:
        res["falha"] = True
    pacote["execucoes"].append({
        "quando": linha["timestamp"], "modo": r.modo, "run_id": r.run_id,
        "status": status, "ordem_id": ordem_id, "qty_enviada": qtd_enviada,
        "plano": plano, "confirmacao": (confirmacao or {}).get("decisao"),
        "linha_csv": linha, "csv_gravado": gravou})
    try:
        salvar_json(caminho_json, pacote)
    except Exception as erro:  # noqa: BLE001
        print(f"   AVISO: nao consegui atualizar o arquivo de auditoria: {_erro_curto(erro, 200)}")

    # ------------------------------------------------ 6. tela
    print(f"Nota do Gestor : {resumo['nota']}"
          + ("   (nao consegui ler a nota: nao opero)" if resumo["revisar"] else ""))
    print(f"Acao do Trader : {resumo['acao_trader'] or 'nao informada'} | "
          f"prazo: {resumo['prazo'] or 'nao informado'}")
    resumo_gestor = secao_do_gestor(texto_final, "Executive Summary")
    if resumo_gestor:
        print(f"Resumo         : {resumo_gestor[:400]}")
    origem = {"fluxo_oficial": "equipe", "pedido_extra": "pergunta extra", "": "-"}
    print(f"Preco de ref.  : {_dolar(preco_ref)} | posicao: {qtd_posicao:g} acoes | "
          f"ordens abertas: {len(ordens2)}")
    if plano["acao"] == "BUY" or stop or alvo:
        print(f"Stop           : {_dolar(stop)} ({origem.get(fonte_stop, fonte_stop)})")
        print(f"Alvo           : {_dolar(alvo)} ({origem.get(fonte_alvo, fonte_alvo)})")
    if plano["risco_retorno"] is not None:
        print(f"Retorno/risco  : {plano['risco_retorno']:.2f}")
    print(f"Plano          : {plano['motivo']}")
    print(f"Resultado      : {status}" + (f" (ordem {ordem_id})" if ordem_id else ""))
    if status == "ENSAIO_NAO_ENVIADA":
        print("                 (ENSAIO: nada foi enviado. Use --enviar para enviar de verdade.)")
    elif status == "NOITE_PLANEJADA":
        print("                 (NOITE: nada foi enviado. Sera conferida na checagem da manha.)")
    elif status.startswith("ERRO_AO_ENVIAR_APOS_CANCELAR"):
        print("ATENCAO: o stop/alvo da posicao JA FOI CANCELADO e a venda falhou. A posicao "
              "continua aberta e SEM protecao. Confira a conta no site da Alpaca AGORA.")
    if r.etapa == "manha" and info["morning_check"] == "sem_fato_relevante":
        print(f"Analise        : a da noite ({pacote.get('data_analise')}), confirmada pela "
              "checagem da manha"
              + (f" | {estado_uso['checagem']} chamada(s) ao Gemini" if estado_uso["checagem"]
                 else ""))
    elif res["reutilizada"]:
        print("Analise        : reaproveitada de hoje")
    else:
        print(f"Analise        : nova | {minutos:.1f} min | "
              f"{uso_analise['chamadas']} chamadas ao Gemini"
              + (f" (+{chamadas_extra} da pergunta extra)" if chamadas_extra else "")
              + (f" (+{chamadas_confirmacao} da confirmacao)" if chamadas_confirmacao else "")
              + (f" (+{estado_uso['checagem']} da checagem)" if estado_uso["checagem"] else ""))
    res["checagem"] = info["morning_check"]
    return res


def processar_seguro(r, ativo, indice, total):
    """processar() com rede de seguranca: um erro inesperado numa acao nao derruba as outras."""
    try:
        return processar(r, ativo, indice, total)
    except Exception as erro:  # noqa: BLE001
        print(f"\nERRO INESPERADO em {ativo}: {_erro_curto(erro)}")
        print("Esta acao foi pulada; as outras continuam. Confira a conta no site da Alpaca.")
        return {"ativo": ativo, "nota": "", "acao": "", "status": "ERRO_INESPERADO", "qty": 0,
                "stop": None, "alvo": None, "rr": None, "reutilizada": False,
                "analise_nova": False, "falha": True, "preco": None}


# --------------------------------------------------------------- resumo final
def mostrar_resumo(r, resultados):
    print("\n" + "=" * 62)
    print(f"RESUMO DA RODADA - MODO {r.modo} - data {r.data}")
    print("=" * 62)
    print(f"{'ACAO':<6}{'NOTA':<13}{'DECISAO':<8}{'RESULTADO':<30}{'QTD':>4}")
    print("-" * 62)
    for x in resultados:
        qtd = f"{x['qty']:g}" if x["qty"] else ""
        print(f"{x['ativo']:<6}{(x['nota'] or '-'):<13}{(x['acao'] or '-'):<8}"
              f"{x['status'][:29]:<30}{qtd:>4}")
    enviadas = sum(1 for x in resultados if x["status"] == "ENVIADA")
    simuladas = sum(1 for x in resultados
                    if x["status"] in ("ENSAIO_NAO_ENVIADA", "NOITE_PLANEJADA"))
    falhas = [x["ativo"] for x in resultados if x["falha"]]
    novas = sum(1 for x in resultados if x["analise_nova"])
    reaprov = sum(1 for x in resultados if x["reutilizada"])
    print("-" * 62)
    if r.enviar:
        print(f"Ordens enviadas na conta PAPER: {enviadas}")
    elif r.etapa == "noite":
        print(f"NOITE: {simuladas} ordem(ns) planejada(s), a conferir na checagem da manha. "
              "Nada foi enviado.")
    else:
        print(f"ENSAIO: {simuladas} ordem(ns) SERIAM enviadas. Nada foi enviado.")
    print(f"Analises novas: {novas} | reaproveitadas: {reaprov}")
    canceladas = [x["ativo"] for x in resultados
                  if x["status"] in ("IGNORADA_CANCELADA_PELO_GESTOR", "IGNORADA_SEM_CONFIRMACAO")]
    if canceladas:
        print(f"Compras NAO feitas na confirmacao do Gestor (simulacao da ordem): "
              f"{', '.join(canceladas)}")
    if r.etapa == "manha":
        confirmadas = sum(1 for x in resultados if x.get("checagem") == "sem_fato_relevante")
        print(f"Checagem da manha: {confirmadas} decisao(oes) da noite confirmada(s); "
              f"{novas} acao(oes) analisada(s) de novo pela equipe.")
    print(f"Chamadas ao Gemini nesta execucao: {r.total_chamadas} | total contado hoje: "
          f"{r.usage.chamadas_hoje()}" + (f" de {r.usage.limite}" if r.usage.limite else ""))
    if r.usage.perto_do_limite():
        print("AVISO: voce esta perto do limite diario do plano gratuito do Gemini.")
    if falhas:
        print(f"ATENCAO: houve falha em: {', '.join(falhas)}. Veja as mensagens acima.")
    print(f"Registro (CSV)       : {r.caminho_log}")
    print(f"Auditoria (JSON)     : {r.pasta_resultados}")
    if r.etapa == "noite":
        print("\nProximo passo: amanha ANTES da abertura rode  rodar_fase3.bat --manha --enviar")
    elif not r.enviar:
        print("\nProximo passo: se estiver tudo certo, rode de novo com  --enviar  "
              "(reaproveita o que ja foi feito hoje).")
    elif enviadas:
        print("\nConfira as ordens no site da Alpaca (conta da Fase 3).")


# ------------------------------------------------------------------------ main
def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    opcoes, nomes, estranhas = ler_argumentos(argv)
    if estranhas:
        print(f"Opcao desconhecida: {' '.join(estranhas)}")
        print("Opcoes validas: --noite --domingo --manha --enviar --refazer --forcar --sem-pausa")
        return 2
    enviar = "--enviar" in opcoes
    if "--noite" in opcoes and "--manha" in opcoes:
        print("ERRO: use --noite OU --manha, nao os dois.")
        return 2
    etapa = "noite" if "--noite" in opcoes else "manha" if "--manha" in opcoes else "unica"
    if etapa == "noite" and enviar:
        print("ERRO: a etapa da noite nunca envia ordens. A noite rode so  --noite ; "
              "as ordens saem de manha com  --manha --enviar .")
        return 2
    modo = "NOITE" if etapa == "noite" else ("ENVIO" if enviar else "ENSAIO")

    try:
        ativos = lista_de_ativos(nomes, os.getenv("TRADE_SYMBOLS"))
    except ValueError as erro:
        print(f"ERRO nas acoes escolhidas: {erro}")
        return 2

    valor_posicao = decimal_do_env("POSITION_SIZE_USD", VALOR_POSICAO_PADRAO)
    if valor_posicao <= 0:
        print("ERRO: POSITION_SIZE_USD precisa ser maior que zero.")
        return 2

    arredondar = (os.getenv("ARREDONDAMENTO") or "baixo").strip().lower()
    if arredondar not in ("baixo", "proximo"):
        print("ERRO: ARREDONDAMENTO no .env precisa ser  baixo  ou  proximo.")
        return 2

    faltando = [n for n in CHAVES_OBRIGATORIAS if vazia(os.getenv(n))]
    if faltando:
        print("ERRO: faltam estas linhas preenchidas no arquivo .env (nesta pasta):")
        for nome in faltando:
            print(f"   {nome}=")
        print("Rode  python verificar_tudo.py  para um passo a passo. Nenhuma ordem foi enviada.")
        return 2

    # --------------------------------------------------------- camada academica
    try:
        ficha = carregar_ficha(PASTA)
    except (OSError, ValueError) as erro:
        print("ERRO: nao encontrei a ficha academica (materiais\\ficha_academica.md).")
        print(f"(detalhe: {_erro_curto(erro, 200)})")
        print("A ficha e a parte central da Fase 3: sem ela nada e analisado.")
        return 2
    faltam_libs = [b for b in BIBLIOTECAS_CALCULO if importlib.util.find_spec(b) is None]
    if faltam_libs:
        print("ERRO: faltam as bibliotecas de calculo da camada academica: "
              + ", ".join(faltam_libs))
        print("Com o ambiente virtual ligado, rode:  pip install statsmodels arch")
        print("(sem elas o painel sairia incompleto e a Fase 3 deixaria de ser a Fase 3). "
              "Nenhuma ordem foi enviada.")
        return 2

    modelo = (os.getenv("MODELO_GEMINI") or "gemini-3.5-flash-lite").strip()
    # Idioma dos textos dos agentes (recurso oficial "output_language"). As linhas que o
    # programa le (**Rating**, **Stop Loss**...) continuam em ingles por regra do codigo oficial.
    idioma = (os.getenv("TRADINGAGENTS_OUTPUT_LANGUAGE") or IDIOMA_PADRAO).strip()
    condicao = (os.getenv("CONDICAO") or CONDICAO_PADRAO).strip()
    data = datetime.now(pytz.timezone("America/New_York")).strftime("%Y-%m-%d")

    print("=== FASE 3 - agentes TradingAgents + camada academica + Alpaca (conta PAPER) ===")
    print(f"Inicio: {datetime.now():%d/%m/%Y %H:%M} (horario deste computador)")
    if etapa == "noite":
        print("ETAPA DA NOITE: a equipe analisa as acoes depois do fechamento. Nenhuma ordem "
              "e enviada; a decisao sera conferida de manha (--manha).")
    elif etapa == "manha":
        print("ETAPA DA MANHA: checagem rapida de noticias sobre a decisao da noite; se houver "
              "fato novo relevante, a equipe analisa de novo.")
    print("MODO: ENVIO REAL na conta PAPER (--enviar). Ordens SERAO enviadas." if enviar
          else "MODO: nenhuma ordem sera enviada.")
    print(f"TradingAgents {tradingagents.__version__} | modelo {modelo} | data {data} "
          f"(Nova York) | idioma dos agentes: {idioma}")
    print(f"Acoes ({len(ativos)}): {', '.join(ativos)} | valor por compra: "
          f"US$ {valor_posicao:,.0f} em acoes inteiras (arredonda para "
          f"{'baixo' if arredondar == 'baixo' else 'a mais proxima'}) | "
          "stop e alvo obrigatorios")
    print(f"Camada academica: ficha {ficha['versao']} (codigo {ficha['sha']}, "
          f"{ficha['palavras']} palavras) + painel quantitativo + simulacao de Monte Carlo | "
          "horizonte: 2 a 5 pregoes\n")

    # --------------------------------------------------------- conta Alpaca
    try:
        corretora = Corretora()
        conta = corretora.conta()
    except Exception as erro:  # noqa: BLE001
        print("NAO CONSEGUI CONECTAR NA ALPACA.")
        print(_erro_curto(erro))
        print("Confira ALPACA_API_KEY e ALPACA_SECRET_KEY no .env: precisam ser as chaves da "
              "conta PAPER da Fase 3. Nenhuma ordem foi enviada.")
        return 2
    print(f"Conta Alpaca conectada. Numero: {conta['numero']} | status: {conta['status']}")
    print(f"Patrimonio: US$ {conta['patrimonio']:,.2f} | caixa: US$ {conta['caixa']:,.2f}")

    pode, mensagens = checar_conta(conta, enviar, (os.getenv("ALPACA_CONTA_ESPERADA") or "").strip())
    for m in mensagens:
        print(m)
    if not pode:
        print("Nenhuma ordem foi enviada.")
        return 2

    # --------------------------------------------------------- dia e mercado
    try:
        if not corretora.dia_de_pregao(data):
            print(f"\nAVISO: {data} nao e dia de pregao na bolsa dos EUA (fim de semana ou feriado).")
            if etapa == "noite" and "--domingo" in opcoes and e_domingo(data):
                print("RODADA DE DOMINGO: a analise usa os precos ate o ultimo pregao e as "
                      "noticias do fim de semana. Nada e enviado; a manha do proximo pregao "
                      "usa esta analise (e checa so o que surgir depois dela).")
            elif etapa == "noite" and "--forcar" not in opcoes:
                print("Etapa da noite pulada: sem pregao hoje, nao ha o que analisar "
                      "(nada gasto do Gemini).")
                return 0
            if enviar and "--forcar" not in opcoes:
                print("Nao envio ordens hoje. Rode no proximo dia util "
                      "(ou use --forcar se tiver certeza).")
                return 2
    except Exception as erro:  # noqa: BLE001
        print(f"(Nao consegui conferir o calendario do mercado: {_erro_curto(erro, 200)})")
        if enviar and "--forcar" not in opcoes:
            print("Por seguranca nao envio ordens sem conferir o calendario. "
                  "Tente de novo (ou use --forcar).")
            return 2
    try:
        relogio = corretora.relogio()
        if relogio["aberto"] and etapa == "manha":
            print("Mercado: JA ABERTO. A etapa da manha deveria rodar antes da abertura; "
                  "ordens enviadas agora executam na hora, ao preco do momento.")
        elif relogio["aberto"]:
            print("Mercado: ABERTO agora. O candle de hoje esta incompleto; a analise oficial "
                  "deve rodar DEPOIS do fechamento.")
        else:
            print(f"Mercado: fechado. Proxima abertura: {_hora_ny(relogio['proxima_abertura'])} "
                  "(Nova York). Ordens enviadas agora ficam na fila ate a abertura.")
    except Exception as erro:  # noqa: BLE001
        print(f"(Nao consegui ver o relogio do mercado: {_erro_curto(erro, 200)})")

    # --------------------------------------------------------- equipe de agentes
    config = build_default_config()
    config.update({
        "llm_provider": "google", "deep_think_llm": modelo, "quick_think_llm": modelo,
        "max_debate_rounds": 1, "max_risk_discuss_rounds": 1, "llm_max_retries": 6,
        "output_language": idioma,
    })
    # Noticias da empresa: Yahoo (oficial) + Benzinga pela Alpaca (desde 03/11/2026).
    registrar_noticias(config)
    contador = ContadorLLM()
    try:
        ta = TradingAgentsGraph(debug=False, config=config, callbacks=[contador])
    except Exception as erro:  # noqa: BLE001
        print("NAO CONSEGUI PREPARAR A EQUIPE DE AGENTES.")
        print(_erro_curto(erro))
        print("Rode  python verificar_tudo.py  para testar a chave do Gemini. "
              "Nenhuma ordem foi enviada.")
        return 2

    pasta_resultados = PASTA / "resultados"
    usage = UsoDiario(PASTA / "cache" / "uso_gemini_diario.json",
                      limite=inteiro_do_env("GEMINI_LIMITE_DIARIO", 500))
    r = SimpleNamespace(
        enviar=enviar, modo=modo, refazer="--refazer" in opcoes, forcar="--forcar" in opcoes,
        modelo=modelo, idioma=idioma, condicao=condicao, etapa=etapa,
        gatilho=max(0.0, decimal_do_env("GATILHO_VARIACAO", 4.0)), pregao_anterior=None,
        data=data, run_id=_agora_utc().strftime("%Y%m%d-%H%M%S"),
        corretora=corretora, conta=conta, ta=ta, contador=contador, usage=usage,
        valor_posicao=valor_posicao, arredondar=arredondar, pasta_resultados=pasta_resultados,
        caminho_log=PASTA / ("decisions_log_fase3_noite.csv" if etapa == "noite"
                             else "decisions_log_fase3.csv" if enviar
                             else "decisions_log_fase3_ensaio.csv"),
        tentativas=max(1, inteiro_do_env("TENTATIVAS", 2)),
        espera=max(0, decimal_do_env("ESPERA_TENTATIVA", 90)),
        carteira=None, comprometido=0.0, cota_acabou=False, parar=False, total_chamadas=0,
        ficha=ficha, precos={}, licao=carregar_licao(PASTA, data_da_licao(data, etapa, opcoes)))
    if r.licao:
        print(f"Licao da autoavaliacao semanal: semana {r.licao['semana']} "
              f"(codigo {r.licao['sha']}) - vai junto com a ficha e o painel.")
    else:
        print("Licao da autoavaliacao semanal: nenhuma valendo hoje.")
    print(f"Noticias da empresa: Yahoo Finance + Benzinga (API de noticias da Alpaca), "
          f"versao {NOTICIAS_VERSAO}; noticias globais: Yahoo Finance.")
    pausa = max(0, decimal_do_env("PAUSA_ENTRE_ATIVOS", 15))
    if etapa == "manha":
        try:
            r.pregao_anterior = corretora.pregao_anterior(data)
            print(f"Decisao da noite usada: a mais recente feita no pregao de "
                  f"{r.pregao_anterior} ou depois (ex.: rodada de domingo).")
        except Exception as erro:  # noqa: BLE001
            print(f"(Nao consegui ver o pregao anterior: {_erro_curto(erro, 200)}. "
                  "Uso a analise da noite mais recente dos ultimos dias.)")

    print(f"Contador local de uso do Gemini hoje: {usage.chamadas_hoje()} chamadas"
          + (f" (limite configurado {usage.limite})." if usage.limite else "."))
    print("Cada acao nova usa em media 25 a 35 chamadas; a rodada completa, 200 a 250.")
    if r.refazer:
        print("--refazer: as analises de hoje serao feitas de novo.")

    resultados = []
    try:
        for i, ativo in enumerate(ativos, start=1):
            resultados.append(processar_seguro(r, ativo, i, len(ativos)))
            if r.parar:
                break
            if i < len(ativos) and resultados[-1]["analise_nova"] and pausa \
                    and "--sem-pausa" not in opcoes:
                print(f"\n(Pausa de {pausa:g} s para nao estourar o limite por minuto do Gemini.)")
                time.sleep(pausa)
    except KeyboardInterrupt:
        print("\n\nINTERROMPIDO por voce (Ctrl+C). Ordens ja enviadas continuam na conta.")
        print("Rode de novo: as analises ja feitas hoje serao reaproveitadas.")
        if resultados:
            mostrar_resumo(r, resultados)
        return 1

    mostrar_resumo(r, resultados)
    if r.parar:
        return 2
    return 1 if any(x["falha"] for x in resultados) else 0


if __name__ == "__main__":
    sys.exit(main())

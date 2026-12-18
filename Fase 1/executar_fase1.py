"""
FASE 1 - v1.1: agente UNICO com o PROMPT BASICO (Condicao 1 do TCC) nas 7 acoes,
operando na conta Alpaca PAPER (simulacao) da Fase 1.

Mesmos parametros e mesma rotina das Fases 2 e 3 (o que muda e so o "cerebro": aqui um
unico modelo, uma unica chamada, so precos e volumes).

COMO USAR (pelos .bat, dois cliques; ou no CMD, dentro da pasta Fase 1):

    verificar_tudo.bat              confere chaves e conexoes (nao analisa nada)
    rodar_fase1.bat                 ENSAIO: analisa as 7, mostra as ordens, NAO envia nada
    rodar_noite.bat                 NOITE (depois do fechamento): analisa, NAO envia
    rodar_manha.bat                 MANHA (antes da abertura): checa o preco e ENVIA

    python executar_fase1.py [opcoes] [acoes]

Opcoes (as mesmas das Fases 2 e 3):
    --noite       etapa da noite: analisa depois do fechamento; nunca envia ordens
    --manha       etapa da manha: usa a analise da noite; se o ultimo negocio fora do
                  pregao (IEX: pos-mercado de ontem ou pre-mercado de hoje) de uma acao
                  andou GATILHO_VARIACAO (4%) ou mais desde o fechamento, o modelo analisa
                  de novo com o preco atualizado e a nova decisao vale para essa acao
    --enviar      envia as ordens de verdade (conta PAPER)
    --refazer     analisa de novo mesmo que ja exista analise de hoje
    --forcar      ignora dois freios: "hoje nao e dia de pregao" e o contador local de uso
                  diario do Gemini
    --sem-pausa   aceito so por compatibilidade (a Fase 1 faz uma chamada por rodada)

REGRAS DE ORDEM: as mesmas das Fases 2 e 3 (ordens.py e copia igual):
    BUY   -> compra US$ 1.000 em acoes inteiras (para baixo), SEMPRE com stop-loss e
             preco-alvo (ordem "bracket"); so sem posicao e sem ordem pendente; confere
             o caixa. Sem stop e alvo validos, NAO compra.
    HOLD  -> nada.      SELL -> fecha a posicao, se houver.
    decisao invalida -> nada.      qualquer duvida -> nada.
A conta e sempre PAPER.
"""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

PASTA = Path(__file__).resolve().parent

for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

import os  # noqa: E402

from comum import (  # noqa: E402
    chave_gemini,
    decimal_do_env,
    esconder_chaves,
    inteiro_do_env,
    linhas_antigas_no_env,
    lista_de_ativos,
    preparar_ambiente,
    vazia,
)

try:
    preparar_ambiente(PASTA)
except ImportError as _erro:
    print("ERRO: falta a biblioteca python-dotenv neste ambiente virtual.")
    print("Rode, no CMD:  \"%~dp0venv\\Scripts\\python.exe\" -m pip install python-dotenv")
    print(f"(detalhe: {_erro})")
    sys.exit(2)

try:
    import pandas as pd  # noqa: E402
    from corretora import Corretora  # noqa: E402
except ImportError as _erro:
    print("ERRO: falta instalar uma biblioteca (alpaca-py ou pandas) neste ambiente virtual.")
    print("Veja o LEIA_ME.txt (requirements.txt).")
    print(f"(detalhe: {_erro})")
    sys.exit(2)

from agente import (  # noqa: E402
    CotaDiariaEsgotada,
    analisar,
    carregar_prompt,
    criar_chamador_gemini,
)
from licao_semanal import bloco as bloco_licao  # noqa: E402
from licao_semanal import carregar as carregar_licao  # noqa: E402
from licao_semanal import registro as registro_licao  # noqa: E402
from medidor import UsoDiario  # noqa: E402
from ordens import VALOR_POSICAO_PADRAO, aplicar_plano, planejar_ordem  # noqa: E402
from registro import (  # noqa: E402
    CAMPOS_LOG,
    SCHEMA,
    buscar_rodada_noite,
    buscar_rodada_salva,
    gravar_log,
    salvar_json,
)

MODELO_PADRAO = "gemini-3.5-flash-lite"
CONDICAO_PADRAO = "C1_basico"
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

CHAVES_ALPACA = ("ALPACA_API_KEY", "ALPACA_SECRET_KEY")
DIAS_DE_DADOS = 45           # dias de calendario buscados (a tabela mostra os 20 ultimos)
MIN_PREGOES = 5              # acao com menos candles fica fora da rodada
FONTE_NIVEIS = "fluxo_oficial"   # stop/alvo vieram na propria decisao (nao ha pergunta extra)


# ---------------------------------------------------------------- utilitarios
def _hora_ny(momento, formato="%d/%m %H:%M"):
    try:
        return pd.Timestamp(momento).tz_convert("America/New_York").strftime(formato)
    except Exception:  # noqa: BLE001
        return str(momento)


def _hoje_ny():
    return pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")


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
    """'rodada_2026-10-28_x.json'; se ja existir, '..._2.json' (nunca sobrescreve)."""
    candidato, n = base, 1
    while (pasta / candidato).exists():
        n += 1
        candidato = f"{base[:-5]}_{n}.json"
    return candidato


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
    Trava de seguranca da conta (igual as Fases 2 e 3). Devolve (pode_continuar, mensagens).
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
                "da conta da Fase 1."]
            ok = False
        else:
            mensagens.append(
                "AVISO: ALPACA_CONTA_ESPERADA esta vazio no .env. Confira no site da Alpaca "
                f"se {conta['numero']} e a conta da Fase 1 e copie o numero para essa linha.")
    if conta["bloqueada"] or conta["status"].upper() != "ACTIVE":
        mensagens.append(f"AVISO: a conta aparece como bloqueada ou nao ativa "
                         f"(status {conta['status']}).")
        if enviar:
            ok = False
    return ok, mensagens


def resultado_checagem(preco_noite, preco_agora, gatilho):
    """
    Checagem da manha da Fase 1 (so preco, sem noticias):
      variacao >= gatilho      -> "fato_relevante"      (o modelo analisa de novo)
      variacao <  gatilho      -> "sem_fato_relevante"  (vale a decisao da noite)
      sem preco de agora/noite -> "checagem_falhou"     (vale a decisao da noite: sem o
                                  preco nao ha informacao nova para reavaliar)
    -> (resultado, variacao_em_%, motivo)
    """
    if not preco_noite or not preco_agora:
        falta = "ultimo negocio fora do pregao" if not preco_agora else "fechamento da noite"
        return ("checagem_falhou", None,
                f"sem o {falta}: vale a decisao da noite")
    variacao = (preco_agora / preco_noite - 1) * 100
    if gatilho > 0 and abs(variacao) >= gatilho:
        return ("fato_relevante", variacao,
                f"variacao de {variacao:+.2f}% desde o fechamento (gatilho {gatilho:g}%)")
    return ("sem_fato_relevante", variacao,
            f"variacao de {variacao:+.2f}% desde o fechamento (abaixo do gatilho de "
            f"{gatilho:g}%)")


def ordem_de_execucao(simbolos, decisoes):
    """Vendas primeiro (liberam caixa), depois compras da maior para a menor confianca,
    depois o resto. Empates mantem a ordem original."""
    def chave(par):
        i, s = par
        d = decisoes.get(s)
        if d and d["acao"] == "SELL":
            return (0, 0.0, i)
        if d and d["acao"] == "BUY":
            return (1, -d["confianca"], i)
        return (2, 0.0, i)
    return [s for _, s in sorted(enumerate(simbolos), key=chave)]


# ------------------------------------------------------------------ dados
def coletar_dados(r, ativos, posicoes, premercado=None, ate=None):
    """
    Junta o que vai para a mensagem do modelo. -> (dados, faltando)
    dados    : {simbolo: {"barras", "posicao", "pregoes", "premercado"}}
    faltando : acoes sem candles suficientes (ficam fora da rodada)
    """
    barras = r.corretora.barras_diarias(ativos, DIAS_DE_DADOS)
    dados, faltando = {}, []
    for s in ativos:
        tabela = barras.get(s)
        if tabela is None or len(tabela) < MIN_PREGOES:
            faltando.append(s)
            continue
        posicao = posicoes.get(s)
        pregoes = None
        if posicao and posicao.get("qty"):
            try:
                compra = r.corretora.data_ultima_compra(s)
                pregoes = r.corretora.pregoes_entre(compra, ate or r.data) if compra else None
            except Exception:  # noqa: BLE001
                pregoes = None
        pm = (premercado or {}).get(s)
        if pm and pm.get("preco") and pm.get("variacao") is None:
            # sem o fechamento da noite: variacao contra o ultimo fechamento da tabela
            pm = dict(pm, variacao=(pm["preco"] / float(tabela["close"].iloc[-1]) - 1) * 100)
        dados[s] = {"barras": tabela, "posicao": posicao, "pregoes": pregoes,
                    "premercado": pm}
    return dados, faltando


def ler_premercado(r, ativos, precos_noite=None):
    """Ultimo negocio IEX fora do pregao (pos-mercado de ontem ou pre-mercado de hoje) de
    cada acao e a variacao desde o fechamento."""
    resultado = {}
    for s in ativos:
        try:
            preco, momento = r.corretora.preco_recente(s)
        except Exception:  # noqa: BLE001
            preco, momento = None, None
        base = (precos_noite or {}).get(s)
        variacao = (preco / base - 1) * 100 if (preco and base) else None
        resultado[s] = {"preco": preco,
                        "hora": _hora_ny(momento, "%d/%m %H:%M") if momento else "",
                        "variacao": variacao}
    return resultado


# ------------------------------------------------------------------ analise
def rodar_analise(r, dados, contexto):
    """
    Uma rodada do modelo, com novas tentativas (TENTATIVAS / ESPERA_TENTATIVA, como nas
    Fases 2 e 3). -> (resultado, erro_texto, cota_do_dia, uso_total)
    """
    uso_total = {"chamadas": 0, "erros": 0, "erros_429": 0, "tokens_entrada": 0,
                 "tokens_saida": 0, "modelo_versao": ""}
    ultimo = ""
    for tentativa in range(1, r.tentativas + 1):
        try:
            resultado = analisar(dados, contexto, r.chamador, r.prompt)
        except CotaDiariaEsgotada as erro:
            uso_total["erros"] += 1
            uso_total["erros_429"] += 1
            return None, _erro_curto(erro), True, uso_total
        except Exception as erro:  # noqa: BLE001
            uso = getattr(erro, "uso_gemini", None) or {}
            for k in ("chamadas", "erros", "erros_429", "tokens_entrada", "tokens_saida"):
                uso_total[k] += int(uso.get(k) or 0)
            _registrar_uso(r, uso.get("chamadas") or 0)
            ultimo = _erro_curto(erro)
            r.ultima_falha = {"erro": ultimo,
                              "mensagem": getattr(erro, "mensagem_enviada", ""),
                              "resposta_bruta": getattr(erro, "resposta_bruta", "")}
            print(f"   Falha na tentativa {tentativa} de {r.tentativas}: {ultimo[:300]}")
            if tentativa < r.tentativas:
                print(f"   Esperando {r.espera:g} s e tentando de novo...")
                time.sleep(r.espera)
            continue
        uso = resultado["uso"]
        for k in ("chamadas", "erros", "erros_429", "tokens_entrada", "tokens_saida"):
            uso_total[k] += int(uso.get(k) or 0)
        uso_total["modelo_versao"] = uso.get("modelo_versao", "")
        _registrar_uso(r, uso.get("chamadas") or 0)
        return resultado, "", False, uso_total
    return None, ultimo, False, uso_total


def analisar_agora(r, etapa, ativos, posicoes, premercado=None, ate=None, extras=None):
    """
    Roda o modelo agora para as `ativos`. -> (caminho, pacote) ou (None, motivo_falha).
    O pacote (JSON de auditoria) e salvo ANTES de qualquer ordem.
    """
    if r.cota_acabou or (r.usage.esgotado() and not r.forcar):
        motivo = ("o limite diario do Gemini ja foi atingido" if r.cota_acabou else
                  f"o contador local marca {r.usage.chamadas_hoje()} chamadas hoje "
                  f"(limite configurado {r.usage.limite})")
        print(f"NAO ANALISADA: {motivo}. Tente de novo depois da meia-noite do horario do "
              "Pacifico (EUA), ou use --forcar se o contador estiver errado.")
        return None, "COTA_DO_DIA"

    try:
        dados, faltando = coletar_dados(r, ativos, posicoes, premercado, ate)
    except Exception as erro:  # noqa: BLE001
        print(f"NAO CONSEGUI LER OS PRECOS NA ALPACA: {_erro_curto(erro)}")
        return None, "ERRO_DADOS_DE_PRECO"
    for s in faltando:
        print(f"ATENCAO: sem candles suficientes para {s}: fica fora desta rodada.")
        r.sem_dados.add(s)
    if not dados:
        print("Nenhuma acao com dados de preco. Nada a analisar.")
        return None, "SEM_DADOS_DE_PRECO"

    contexto = {"data": r.data, "etapa": etapa, "caixa": r.caixa_inicial,
                "valor_compra": r.valor_posicao, "mercado_aberto": r.mercado_aberto,
                "licao": bloco_licao(r.licao)}
    print(f"Enviando as {len(dados)} acoes ao modelo {r.modelo} (1 chamada)...")
    inicio = time.time()
    resultado, erro_txt, cota, uso = rodar_analise(r, dados, contexto)
    minutos = (time.time() - inicio) / 60
    r.total_chamadas += uso["chamadas"]

    if resultado is None:
        if cota:
            r.cota_acabou = True
            print("\nO LIMITE DIARIO DO GEMINI ACABOU.")
        print("NAO CONSEGUI A DECISAO DO MODELO. Nenhuma ordem enviada.")
        falha = getattr(r, "ultima_falha", None) or {}
        salvar_json(r.pasta_resultados / _nome_livre(
                        r.pasta_resultados, f"rodada_{r.data}_{r.run_id}_erro.json"),
                    {"schema": SCHEMA, "status_analise": "erro", "etapa": etapa,
                     "ativos": list(dados), "data_analise": r.data, "run_id": r.run_id,
                     "modelo": r.modelo, "prompt_versao": r.prompt["versao"],
                     "prompt_sha": r.prompt["sha"], "erro": erro_txt, "uso_llm": uso,
                     "mensagem": falha.get("mensagem", ""),
                     "resposta_bruta": falha.get("resposta_bruta", "")})
        return None, (erro_txt.split(":")[0] or "ERRO")

    pacote = {
        "schema": SCHEMA, "status_analise": "ok", "etapa": etapa,
        "ativos": list(dados), "data_analise": r.data, "run_id": r.run_id,
        "criado_em": _agora_utc().isoformat(), "modelo": r.modelo,
        "modelo_versao": uso.get("modelo_versao", ""), "provider": "google",
        "condicao": r.condicao, "prompt_versao": resultado["prompt_versao"],
        "prompt_sha": resultado["prompt_sha"], "minutos": round(minutos, 2), "uso_llm": uso,
        "conta_numero": r.conta["numero"], "caixa_informado": r.caixa_inicial,
        "mercado_aberto_na_analise": bool(r.mercado_aberto),
        "pregoes_em_posicao": {s: d["pregoes"] for s, d in dados.items()},
        "premercado": {s: d["premercado"] for s, d in dados.items() if d["premercado"]},
        "prompt_sistema": resultado["sistema"], "mensagem": resultado["mensagem"],
        "resposta_bruta": resultado["resposta_bruta"],
        "resumo": {"analise": resultado["analise"], "decisoes": resultado["decisoes"]},
        "licao_semanal": registro_licao(r.licao),
        "precos_ref": {}, "checagens": {}, "execucoes": [],
    }
    pacote.update(extras or {})
    caminho = r.pasta_resultados / _nome_livre(r.pasta_resultados,
                                               f"rodada_{r.data}_{r.run_id}.json")
    salvar_json(caminho, pacote)
    print(f"Modelo respondeu em {minutos * 60:.0f} s"
          + (f" (versao {uso['modelo_versao']})" if uso.get("modelo_versao") else "") + ".")
    return caminho, pacote


def _serve(r, pacote):
    return (pacote is not None and pacote.get("modelo") == r.modelo
            and pacote.get("prompt_sha") == r.prompt["sha"])


# ------------------------------------------------------------ decisao da rodada
def decidir(r, ativos, posicoes):
    """
    Decide de onde vem a decisao de cada acao. Devolve {simbolo: fonte} ou None (falha).
    fonte = {"caminho", "pacote", "decisao", "nova", "reutilizada", "info", "premercado"}
    """
    fontes = {}

    def preencher(caminho, pacote, simbolos, nova, info_por_simbolo=None, reutilizada=False):
        for s in simbolos:
            fontes[s] = {"caminho": caminho, "pacote": pacote, "nova": nova,
                         "reutilizada": reutilizada,
                         "decisao": pacote["resumo"]["decisoes"].get(s),
                         "info": (info_por_simbolo or {}).get(s, {}),
                         "premercado": (pacote.get("premercado") or {}).get(s)}

    info_base = {"stage": r.etapa.upper(), "morning_check": "", "check_reason": "",
                 "night_rating": "", "premarket_change": ""}

    # ------------------------------------------------ noite / unica
    if r.etapa != "manha":
        caminho, pacote = None, None
        if not r.refazer:
            etapas = ("noite",) if r.etapa == "noite" else ("noite", "unica")
            caminho, pacote = buscar_rodada_salva(r.pasta_resultados, r.data, etapas, ativos)
            if not _serve(r, pacote):
                caminho, pacote = None, None
            elif pacote.get("mercado_aberto_na_analise") and not r.mercado_aberto:
                # analise feita com o pregao em andamento (candle parcial): depois do
                # fechamento ela NAO e reaproveitada
                print(f"A analise de hoje ({caminho.name}) foi feita com o mercado aberto "
                      "(dados parciais): analisando de novo com o candle completo.")
                caminho, pacote = None, None
        if pacote is not None:
            print(f"Analise de hoje ja existe ({caminho.name}): reaproveitando. "
                  "Use --refazer para analisar de novo.")
            preencher(caminho, pacote, ativos, nova=False,
                      info_por_simbolo={s: dict(info_base) for s in ativos}, reutilizada=True)
            return fontes
        caminho, pacote = analisar_agora(r, r.etapa, ativos, posicoes)
        if caminho is None:
            r.motivo_falha = pacote
            return None
        preencher(caminho, pacote, pacote["ativos"], nova=True,
                  info_por_simbolo={s: dict(info_base) for s in pacote["ativos"]})
        return fontes

    # ------------------------------------------------ manha
    # a) o modelo ja reanalisou hoje de manha? (rodar a manha 2x nao gasta Gemini)
    cam_m, manha = (None, None)
    if not r.refazer:
        cam_m, manha = buscar_rodada_salva(r.pasta_resultados, r.data, ("manha",))
        if not _serve(r, manha):
            cam_m, manha = None, None

    # b) a analise da noite do pregao anterior
    cam_n, noite = buscar_rodada_noite(r.pasta_resultados, r.data, r.pregao_anterior,
                                       ativos=ativos)
    if not _serve(r, noite):
        cam_n, noite = None, None

    if noite is None:
        print("Sem analise da noite do pregao anterior "
              f"({r.pregao_anterior or 'desconhecido'}): o modelo analisa agora.")
        info = {s: dict(info_base, morning_check="sem_analise_noite",
                        check_reason="nao ha analise da noite do pregao anterior "
                                     f"({r.pregao_anterior or 'desconhecido'})")
                for s in ativos}
        if manha is not None and manha.get("origem_noite", "") == "" \
                and set(ativos) <= set(manha["ativos"]):
            print(f"A analise desta manha ja existe ({cam_m.name}): reaproveitando.")
            preencher(cam_m, manha, ativos, nova=False, info_por_simbolo=info,
                      reutilizada=True)
            return fontes
        premercado = ler_premercado(r, ativos)
        caminho, pacote = analisar_agora(r, "manha", ativos, posicoes, premercado,
                                         ate=r.pregao_anterior,
                                         extras={"origem_noite": "",
                                                 "aplicada_a": list(ativos)})
        if caminho is None:
            r.motivo_falha = pacote
            return None
        preencher(caminho, pacote, pacote["ativos"], nova=True, info_por_simbolo=info)
        return fontes

    # c) checagem de preco de cada acao (guardada na analise da noite)
    checagens = noite.setdefault("checagens", {})
    feitas = checagens.get(r.data) if not r.refazer else None
    if feitas and set(ativos) <= set(feitas):
        print("A checagem de preco desta manha ja foi feita: reaproveitando.")
    else:
        print("Checagem da manha: ultimo negocio fora do pregao (IEX) de cada acao contra o "
              "fechamento usado na noite...")
        pm = ler_premercado(r, ativos, noite.get("precos_ref"))
        feitas = {}
        for s in ativos:
            resultado, variacao, motivo = resultado_checagem(
                (noite.get("precos_ref") or {}).get(s), pm[s]["preco"], r.gatilho)
            feitas[s] = {"resultado": resultado, "variacao": variacao, "motivo": motivo,
                         "preco_agora": pm[s]["preco"], "hora": pm[s]["hora"],
                         "preco_noite": (noite.get("precos_ref") or {}).get(s),
                         "quando": _agora_utc().isoformat()}
        checagens[r.data] = feitas
        salvar_json(cam_n, noite)

    info = {}
    for s in ativos:
        chk = feitas[s]
        noite_dec = noite["resumo"]["decisoes"].get(s)
        info[s] = dict(info_base, morning_check=chk["resultado"], check_reason=chk["motivo"],
                       night_rating=noite_dec["acao"] if noite_dec else "",
                       premarket_change=(round(chk["variacao"], 2)
                                         if chk["variacao"] is not None else ""))
        texto = {"sem_fato_relevante": "vale a decisao da noite",
                 "checagem_falhou": "vale a decisao da noite",
                 "fato_relevante": "VARIACAO GRANDE -> o modelo analisa de novo"}
        print(f"   {s:<6} {chk['motivo']} -> {texto[chk['resultado']]}")

    gatilhadas = [s for s in ativos if feitas[s]["resultado"] == "fato_relevante"]
    preencher(cam_n, noite, ativos, nova=False, info_por_simbolo=info, reutilizada=True)
    if not gatilhadas:
        return fontes

    if manha is not None and manha.get("origem_noite") == cam_n.name \
            and set(gatilhadas) <= set(manha.get("aplicada_a") or []):
        print(f"A reanalise desta manha ja existe ({cam_m.name}): reaproveitando.")
        caminho, pacote, nova = cam_m, manha, False
    else:
        premercado = {s: {"preco": feitas[s]["preco_agora"], "hora": feitas[s]["hora"],
                          "variacao": feitas[s]["variacao"]} for s in ativos}
        caminho, pacote = analisar_agora(r, "manha", ativos, posicoes, premercado,
                                         ate=r.pregao_anterior,
                                         extras={"origem_noite": cam_n.name,
                                                 "aplicada_a": gatilhadas,
                                                 "checagem": feitas})
        nova = True
        if caminho is None:
            # sem a reanalise, as acoes com variacao grande nao operam (na duvida, nada)
            for s in gatilhadas:
                fontes[s]["decisao"] = None
                fontes[s]["motivo_sem_decisao"] = "reanalise_falhou"
                fontes[s]["info"]["check_reason"] += " | reanalise falhou: nao opero"
            r.falhou_reanalise = True
            return fontes
    for s in gatilhadas:
        if s in pacote["resumo"]["decisoes"]:
            fontes[s].update(caminho=caminho, pacote=pacote, nova=nova, reutilizada=not nova,
                             decisao=pacote["resumo"]["decisoes"][s],
                             premercado=(pacote.get("premercado") or {}).get(s))
        else:   # ficou sem dado na reanalise: na duvida, nada
            fontes[s].update(decisao=None, motivo_sem_decisao="reanalise_sem_dados")
    return fontes


# ------------------------------------------------------------- uma acao
def processar(r, ativo, fonte, contas):
    """Planeja e (se for o caso) envia a ordem de UMA acao. Nunca levanta excecao."""
    print("\n" + "-" * 62)
    print(f"{ativo}")
    print("-" * 62)
    res = {"ativo": ativo, "decisao": "", "acao": "", "status": "NAO_PROCESSADA", "qty": 0,
           "falha": False, "reutilizada": fonte["reutilizada"], "nova": fonte["nova"]}
    pacote, decisao, info = fonte["pacote"], fonte["decisao"], fonte["info"]
    pacote.setdefault("execucoes", [])

    def gravar(linha):
        try:
            gravar_log(r.caminho_log, linha)
            return True
        except Exception as erro:  # noqa: BLE001
            print(f"   AVISO: nao consegui gravar no CSV ({_erro_curto(erro, 200)}). "
                  "Se ele estiver aberto no Excel, feche. A linha fica salva no arquivo "
                  "de auditoria (.json).")
            return False

    posicoes, conta = contas["posicoes"], contas["conta"]
    qtd_posicao = posicoes.get(ativo, {}).get("qty", 0.0)
    try:
        ordens_abertas = r.corretora.ordens_abertas(ativo)
    except Exception as erro:  # noqa: BLE001
        print(f"NAO CONSEGUI LER AS ORDENS ABERTAS: {_erro_curto(erro)}. Nenhuma ordem enviada.")
        res.update(status="ERRO_LEITURA_CONTA", falha=True)
        return res
    try:
        preco_ref = r.corretora.ultimo_preco(ativo)
    except Exception as erro:  # noqa: BLE001
        print(f"(Nao consegui o preco de referencia: {_erro_curto(erro, 200)})")
        preco_ref = None
    if r.etapa in ("noite", "unica") and pacote.get("data_analise") == r.data and preco_ref:
        pacote.setdefault("precos_ref", {})[ativo] = preco_ref   # base da checagem da manha

    # ---------------------------------------------- plano (regras iguais as Fases 2 e 3)
    if decisao is None:
        plano = None
        motivo = fonte.get("motivo_sem_decisao") or "resposta_invalida"
        status, ordem_id, qtd_enviada = f"SEM_DECISAO_VALIDA: {motivo}", "", 0
        acao_final = ""
    else:
        pedido = {"nota": decisao["acao"].lower(), "revisar": False,
                  "stop": decisao["stop"], "alvo": decisao["alvo"]}
        caixa_livre = conta["caixa"] - r.comprometido
        plano = planejar_ordem(pedido, qtd_posicao, len(ordens_abertas), preco_ref,
                               r.valor_posicao, caixa_livre, r.arredondar)
        status, ordem_id, qtd_enviada = aplicar_plano(r.corretora, ativo, plano, r.enviar)
        if r.etapa == "noite" and status == "ENSAIO_NAO_ENVIADA":
            status = "NOITE_PLANEJADA"          # sera confirmada (ou nao) de manha
        if plano["acao"] == "BUY" and plano["executar"] and status in (
                "ENVIADA", "ENSAIO_NAO_ENVIADA", "NOITE_PLANEJADA"):
            r.comprometido += plano["qty"] * (preco_ref or 0)
        acao_final = "" if plano["status"] == "IGNORADA_NOTA_ILEGIVEL" else plano["acao"]
    res.update(decisao=decisao["acao"] if decisao else "", acao=acao_final, status=status,
               qty=plano["qty"] if plano and plano["executar"] else 0)
    if status.startswith(("ERRO_AO_ENVIAR", "SEM_DECISAO_VALIDA")):
        res["falha"] = True

    # ---------------------------------------------- registro
    uso = pacote.get("uso_llm") or {}
    primeira = fonte["nova"] and not r.uso_ja_gravado.get(fonte["caminho"].name)
    if primeira:
        r.uso_ja_gravado[fonte["caminho"].name] = True
    stop = decisao["stop"] if decisao else None
    alvo = decisao["alvo"] if decisao else None
    linha = _linha_log(
        run_id=r.run_id, timestamp=_agora_utc().isoformat(), symbol=ativo, model=r.modelo,
        action=acao_final, confidence=decisao["confianca"] if decisao else "",
        ref_price=round(preco_ref, 2) if preco_ref else "",
        stop_loss=stop or "", take_profit=alvo or "", qty_ordered=qtd_enviada,
        reasoning=decisao["justificativa"] if decisao else "",
        analysis=pacote["resumo"].get("analise", ""), qty_before=qtd_posicao,
        order_status=status, order_id=ordem_id,
        condition=r.condicao, provider="google", mode=r.modo, analysis_date=r.data,
        rating=decisao["acao"] if decisao else "", trader_action="",
        time_horizon=(decisao["prazo"] or "") if decisao else "",
        risk_reward=(plano["risco_retorno"] if plano and plano["risco_retorno"] is not None
                     else ""),
        stop_source=FONTE_NIVEIS if stop else "", target_source=FONTE_NIVEIS if alvo else "",
        open_orders_before=len(ordens_abertas), analysis_reused=fonte["reutilizada"],
        llm_calls=uso.get("chamadas", 0) if primeira else 0,
        tokens_in=uso.get("tokens_entrada", 0) if primeira else 0,
        tokens_out=uso.get("tokens_saida", 0) if primeira else 0,
        minutes=pacote.get("minutos", "") if primeira else 0,
        account_number=r.conta["numero"], tradingagents_version="",
        audit_file=fonte["caminho"].name,
        stage=info.get("stage", r.etapa.upper()), morning_check=info.get("morning_check", ""),
        check_reason=info.get("check_reason", ""), night_rating=info.get("night_rating", ""),
        prompt_version=pacote.get("prompt_versao", ""), prompt_sha=pacote.get("prompt_sha", ""),
        days_held=(pacote.get("pregoes_em_posicao") or {}).get(ativo) or "",
        premarket_change=info.get("premarket_change", ""))
    gravou = gravar(linha)
    if not gravou:
        res["falha"] = True
    pacote["execucoes"].append({
        "quando": linha["timestamp"], "modo": r.modo, "etapa": r.etapa, "run_id": r.run_id,
        "ativo": ativo, "status": status, "ordem_id": ordem_id, "qty_enviada": qtd_enviada,
        "plano": plano, "linha_csv": linha, "csv_gravado": gravou})
    r.pacotes_alterados[fonte["caminho"]] = pacote
    try:
        salvar_json(fonte["caminho"], pacote)
    except Exception as erro:  # noqa: BLE001
        print(f"   AVISO: nao consegui atualizar o arquivo de auditoria: {_erro_curto(erro, 200)}")

    # ---------------------------------------------- tela
    if decisao:
        print(f"Decisao do modelo : {decisao['acao']} (confianca {decisao['confianca']:.2f})"
              + (f" | prazo: {decisao['prazo']}" if decisao.get("prazo") else ""))
        print(f"Justificativa     : {decisao['justificativa'][:400]}")
    else:
        print("Decisao do modelo : nenhuma decisao valida para esta acao (nao opero)")
    print(f"Preco de ref.     : {_dolar(preco_ref)} | posicao: {qtd_posicao:g} acoes | "
          f"ordens abertas: {len(ordens_abertas)}")
    if decisao and (decisao["acao"] == "BUY" or stop or alvo):
        print(f"Stop / Alvo       : {_dolar(stop)} / {_dolar(alvo)}")
    if plano and plano["risco_retorno"] is not None:
        print(f"Retorno/risco     : {plano['risco_retorno']:.2f}")
    if plano:
        print(f"Plano             : {plano['motivo']}")
    print(f"Resultado         : {status}" + (f" (ordem {ordem_id})" if ordem_id else ""))
    if status == "ENSAIO_NAO_ENVIADA":
        print("                    (ENSAIO: nada foi enviado. Use --enviar para enviar.)")
    elif status == "NOITE_PLANEJADA":
        print("                    (NOITE: nada foi enviado. Sera conferida de manha.)")
    elif status.startswith("ERRO_AO_ENVIAR_APOS_CANCELAR"):
        print("ATENCAO: o stop/alvo da posicao JA FOI CANCELADO e a venda falhou. A posicao "
              "continua aberta e SEM protecao. Confira a conta no site da Alpaca AGORA.")
    res["checagem"] = info.get("morning_check", "")
    return res


def processar_seguro(r, ativo, fonte, contas):
    """processar() com rede de seguranca: um erro inesperado numa acao nao derruba as outras."""
    try:
        return processar(r, ativo, fonte, contas)
    except Exception as erro:  # noqa: BLE001
        print(f"\nERRO INESPERADO em {ativo}: {_erro_curto(erro)}")
        print("Esta acao foi pulada; as outras continuam. Confira a conta no site da Alpaca.")
        return {"ativo": ativo, "decisao": "", "acao": "", "status": "ERRO_INESPERADO",
                "qty": 0, "falha": True, "reutilizada": False, "nova": False}


def registrar_sem_decisao(r, ativos, motivo):
    """Uma linha por acao quando a rodada nao conseguiu decisao (igual as outras fases)."""
    resultados = []
    for s in ativos:
        try:
            gravar_log(r.caminho_log, _linha_log(
                run_id=r.run_id, timestamp=_agora_utc().isoformat(), symbol=s,
                model=r.modelo, order_status=f"SEM_DECISAO_VALIDA: {motivo}",
                condition=r.condicao, provider="google", mode=r.modo, analysis_date=r.data,
                account_number=r.conta["numero"], stage=r.etapa.upper(),
                prompt_version=r.prompt["versao"], prompt_sha=r.prompt["sha"]))
        except Exception as erro:  # noqa: BLE001
            print(f"   AVISO: nao consegui gravar no CSV ({_erro_curto(erro, 200)}).")
        resultados.append({"ativo": s, "decisao": "", "acao": "",
                           "status": f"SEM_DECISAO_VALIDA: {motivo}", "qty": 0, "falha": True,
                           "reutilizada": False, "nova": False})
    return resultados


# --------------------------------------------------------------- resumo final
def mostrar_resumo(r, resultados):
    print("\n" + "=" * 62)
    print(f"RESUMO DA RODADA - FASE 1 - MODO {r.modo} - data {r.data}")
    print("=" * 62)
    print(f"{'ACAO':<6}{'MODELO':<8}{'PLANO':<8}{'RESULTADO':<36}{'QTD':>4}")
    print("-" * 62)
    for x in resultados:
        qtd = f"{x['qty']:g}" if x["qty"] else ""
        print(f"{x['ativo']:<6}{(x['decisao'] or '-'):<8}{(x['acao'] or '-'):<8}"
              f"{x['status'][:35]:<36}{qtd:>4}")
    enviadas = sum(1 for x in resultados if x["status"] == "ENVIADA")
    simuladas = sum(1 for x in resultados
                    if x["status"] in ("ENSAIO_NAO_ENVIADA", "NOITE_PLANEJADA"))
    falhas = [x["ativo"] for x in resultados if x["falha"]]
    print("-" * 62)
    if r.enviar:
        print(f"Ordens enviadas na conta PAPER: {enviadas}")
    elif r.etapa == "noite":
        print(f"NOITE: {simuladas} ordem(ns) planejada(s), a conferir na checagem da manha. "
              "Nada foi enviado.")
    else:
        print(f"ENSAIO: {simuladas} ordem(ns) SERIAM enviadas. Nada foi enviado.")
    novas = any(x.get("nova") for x in resultados)
    print(f"Analise: {'nova' if novas else 'reaproveitada'} | prompt {r.prompt['versao']} "
          f"(codigo {r.prompt['sha']})")
    if r.etapa == "manha":
        confirmadas = sum(1 for x in resultados if x.get("checagem") in (
            "sem_fato_relevante", "checagem_falhou"))
        reanal = sum(1 for x in resultados if x.get("checagem") == "fato_relevante")
        print(f"Checagem da manha: {confirmadas} decisao(oes) da noite mantida(s); "
              f"{reanal} acao(oes) analisada(s) de novo.")
    print(f"Chamadas ao Gemini nesta execucao: {r.total_chamadas} | total contado hoje "
          f"(so a Fase 1): {r.usage.chamadas_hoje()}"
          + (f" de {r.usage.limite}" if r.usage.limite else ""))
    if r.usage.perto_do_limite():
        print("AVISO: voce esta perto do limite diario do plano gratuito do Gemini.")
    if falhas:
        print(f"ATENCAO: houve falha em: {', '.join(falhas)}. Veja as mensagens acima.")
    print(f"Registro (CSV)       : {r.caminho_log}")
    print(f"Auditoria (JSON)     : {r.pasta_resultados}")
    if r.etapa == "noite":
        print("\nProximo passo: amanha ANTES da abertura rode  rodar_manha.bat")
    elif not r.enviar:
        print("\nProximo passo: se estiver tudo certo, rode de novo com  --enviar  "
              "(reaproveita o que ja foi feito hoje).")
    elif enviadas:
        print("\nConfira as ordens no site da Alpaca (conta da Fase 1).")


# ------------------------------------------------------------------------ main
def main(argv=None, corretora=None, chamador=None, pasta=None):
    """corretora, chamador e pasta so sao passados pelos testes (offline)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    base = Path(pasta) if pasta else PASTA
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

    faltando = [n for n in CHAVES_ALPACA if vazia(os.getenv(n))]
    if not chave_gemini() and chamador is None:
        faltando.insert(0, "GOOGLE_API_KEY")
    if faltando:
        print("ERRO: faltam estas linhas preenchidas no arquivo .env (nesta pasta):")
        for nome in faltando:
            print(f"   {nome}=")
        print("Rode  verificar_tudo.bat  para um passo a passo. Nenhuma ordem foi enviada.")
        return 2

    modelo = (os.getenv("MODELO_GEMINI") or MODELO_PADRAO).strip()
    condicao = (os.getenv("CONDICAO") or CONDICAO_PADRAO).strip()
    try:
        prompt = carregar_prompt()
    except (OSError, ValueError) as erro:
        print(f"ERRO: {erro}")
        print("Nenhuma ordem foi enviada.")
        return 2
    data = _hoje_ny()

    print("=== FASE 1 - agente unico com prompt basico + Alpaca (conta PAPER) ===")
    print(f"Inicio: {datetime.now():%d/%m/%Y %H:%M} (horario deste computador)")
    if etapa == "noite":
        print("ETAPA DA NOITE: o modelo analisa as acoes depois do fechamento. Nenhuma ordem "
              "e enviada; a decisao sera conferida de manha (--manha).")
    elif etapa == "manha":
        print("ETAPA DA MANHA: checagem do ultimo preco fora do pregao contra a decisao da noite; se "
              "uma acao andou muito, o modelo analisa de novo.")
    print("MODO: ENVIO REAL na conta PAPER (--enviar). Ordens SERAO enviadas." if enviar
          else "MODO: nenhuma ordem sera enviada.")
    print(f"Modelo {modelo} | prompt {prompt['versao']} (codigo {prompt['sha']}) | "
          f"data {data} (Nova York) | condicao {condicao}")
    print(f"Acoes ({len(ativos)}): {', '.join(ativos)} | valor por compra: "
          f"US$ {valor_posicao:,.0f} em acoes inteiras (arredonda para "
          f"{'baixo' if arredondar == 'baixo' else 'a mais proxima'}) | "
          "stop e alvo obrigatorios | sem limite de posicoes\n")
    if "latest" in modelo.lower():
        print(f"AVISO: MODELO_GEMINI={modelo} e um apelido que muda de versao sozinho. As "
              f"Fases 2 e 3 usam a versao fixa {MODELO_PADRAO}.")
    antigas = linhas_antigas_no_env()
    if antigas:
        print(f"AVISO: o .env ainda tem linhas da versao antiga, que sao IGNORADAS: "
              f"{', '.join(antigas)}. Veja o LEIA_ME.txt (pode apaga-las).")

    # --------------------------------------------------------- conta Alpaca
    try:
        corretora = corretora or Corretora()
        conta = corretora.conta()
    except Exception as erro:  # noqa: BLE001
        print("NAO CONSEGUI CONECTAR NA ALPACA.")
        print(_erro_curto(erro))
        print("Confira ALPACA_API_KEY e ALPACA_SECRET_KEY no .env: precisam ser as chaves da "
              "conta PAPER da Fase 1. Nenhuma ordem foi enviada.")
        return 2
    print(f"Conta Alpaca conectada. Numero: {conta['numero']} | status: {conta['status']}")
    print(f"Patrimonio: US$ {conta['patrimonio']:,.2f} | caixa: US$ {conta['caixa']:,.2f}")

    pode, mensagens = checar_conta(conta, enviar,
                                   (os.getenv("ALPACA_CONTA_ESPERADA") or "").strip())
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
    mercado_aberto = False
    try:
        relogio = corretora.relogio()
        mercado_aberto = relogio["aberto"]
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

    # --------------------------------------------------------- rodada
    if chamador is None:
        try:
            chamador = criar_chamador_gemini(chave_gemini(), modelo)
        except ImportError as erro:
            print("ERRO: falta a biblioteca do Gemini (google-genai) neste ambiente virtual.")
            print(f"(detalhe: {erro})")
            return 2
    pasta_resultados = base / "resultados"
    pasta_resultados.mkdir(parents=True, exist_ok=True)
    usage = UsoDiario(base / "cache" / "uso_gemini_diario.json",
                      limite=inteiro_do_env("GEMINI_LIMITE_DIARIO", 500))
    r = SimpleNamespace(
        enviar=enviar, modo=modo, refazer="--refazer" in opcoes, forcar="--forcar" in opcoes,
        modelo=modelo, condicao=condicao, etapa=etapa, prompt=prompt, chamador=chamador,
        gatilho=max(0.0, decimal_do_env("GATILHO_VARIACAO", 4.0)), pregao_anterior=None,
        data=data, run_id=_agora_utc().strftime("%Y%m%d-%H%M%S"),
        corretora=corretora, conta=conta, usage=usage, caixa_inicial=conta["caixa"],
        valor_posicao=valor_posicao, arredondar=arredondar, pasta_resultados=pasta_resultados,
        mercado_aberto=mercado_aberto,
        caminho_log=base / ("decisions_log_fase1_noite.csv" if etapa == "noite"
                             else "decisions_log_fase1.csv" if enviar
                             else "decisions_log_fase1_ensaio.csv"),
        tentativas=max(1, inteiro_do_env("TENTATIVAS", 2)),
        espera=max(0, decimal_do_env("ESPERA_TENTATIVA", 90)),
        comprometido=0.0, cota_acabou=False, total_chamadas=0, sem_dados=set(),
        motivo_falha="", falhou_reanalise=False, uso_ja_gravado={}, pacotes_alterados={},
        licao=carregar_licao(base, data_da_licao(data, etapa, opcoes)))
    if r.licao:
        print(f"Licao da autoavaliacao semanal: semana {r.licao['semana']} "
              f"(codigo {r.licao['sha']}) - vai junto na mensagem ao modelo.")
    else:
        print("Licao da autoavaliacao semanal: nenhuma valendo hoje.")
    if etapa == "manha":
        try:
            r.pregao_anterior = corretora.pregao_anterior(data)
            print(f"Decisao da noite usada: a mais recente feita no pregao de "
                  f"{r.pregao_anterior} ou depois (ex.: rodada de domingo).")
        except Exception as erro:  # noqa: BLE001
            print(f"(Nao consegui ver o pregao anterior: {_erro_curto(erro, 200)}. "
                  "Uso a analise da noite mais recente dos ultimos dias.)")
    print(f"Contador local de uso do Gemini hoje (Fase 1): {usage.chamadas_hoje()} chamadas"
          + (f" (limite configurado {usage.limite})." if usage.limite else "."))
    if r.refazer:
        print("--refazer: a analise de hoje sera feita de novo.")

    try:
        try:
            posicoes = corretora.posicoes()
        except Exception as erro:  # noqa: BLE001
            print(f"NAO CONSEGUI LER AS POSICOES: {_erro_curto(erro)}. Nenhuma ordem enviada.")
            return 1
        fontes = decidir(r, ativos, posicoes)
        if fontes is None:
            resultados = registrar_sem_decisao(r, ativos, r.motivo_falha or "ERRO")
            mostrar_resumo(r, resultados)
            return 1

        # conta de novo (a analise pode ter demorado) e trava da conta
        try:
            conta2 = corretora.conta()
            posicoes2 = corretora.posicoes()
        except Exception as erro:  # noqa: BLE001
            print(f"NAO CONSEGUI LER A CONTA DEPOIS DA ANALISE: {_erro_curto(erro)}")
            print("Nenhuma ordem enviada. A analise esta salva e sera reaproveitada.")
            return 1
        if conta2["numero"] != conta["numero"]:
            print("PARE: o numero da conta mudou durante a rodada. Nenhuma ordem enviada.")
            return 2
        contas = {"conta": conta2, "posicoes": posicoes2}

        decisoes = {s: f["decisao"] for s, f in fontes.items()}
        ordem = ordem_de_execucao([s for s in ativos if s in fontes], decisoes)
        resultados = [processar_seguro(r, s, fontes[s], contas) for s in ordem]
        resultados += registrar_sem_decisao(
            r, [s for s in ativos if s not in fontes], "SEM_DADOS_DE_PRECO") \
            if any(s not in fontes for s in ativos) else []
        for caminho, pacote in r.pacotes_alterados.items():
            try:
                salvar_json(caminho, pacote)
            except Exception as erro:  # noqa: BLE001
                print(f"   AVISO: nao consegui atualizar {caminho.name}: {_erro_curto(erro, 200)}")
    except KeyboardInterrupt:
        print("\n\nINTERROMPIDO por voce (Ctrl+C). Ordens ja enviadas continuam na conta.")
        print("Rode de novo: a analise ja feita hoje sera reaproveitada.")
        return 1

    mostrar_resumo(r, resultados)
    return 1 if any(x["falha"] for x in resultados) else 0


if __name__ == "__main__":
    sys.exit(main())

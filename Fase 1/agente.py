"""
FASE 1 - o agente unico com o PROMPT BASICO (Condicao 1 do TCC).

O modelo recebe um prompt de sistema generico (prompt_basico.txt) e, a cada rodada, o
historico recente de precos das 7 acoes JUNTAS, numa UNICA chamada. Ele compara as
acoes entre si e devolve uma decisao por acao: BUY, SELL ou HOLD, com confianca de 0 a
1 e, nas compras, stop-loss, preco-alvo e prazo (2 a 5 pregoes).

Parametros iguais aos das Fases 2 e 3: modelo gemini-3.5-flash-lite (versao fixa, sem
modelo reserva), temperatura e "thinking" no padrao do proprio Gemini (as Fases 2 e 3
tambem nao mudam esses valores), limite de 600 s por chamada e novas tentativas so em
erro passageiro (429 por minuto, 500, 502, 503, 504, queda de conexao).

Nada aqui usa a Alpaca: os dados chegam prontos (executar_fase1.py). A chamada ao
Gemini e um parametro (`chamador`), entao tudo da para testar offline.
"""
import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from medidor import cota_diaria_esgotada

PASTA = Path(__file__).resolve().parent
ARQUIVO_PROMPT = PASTA / "prompt_basico.txt"

N_PREGOES_MOSTRADOS = 20     # linhas da tabela de cada acao (igual a versao anterior)
HORIZONTE = 5                # swing trade de 2 a 5 pregoes (igual a Fase 3)
ERROS_PASSAGEIROS = (429, 500, 502, 503, 504)
ESPERAS = (4, 8, 16, 32, 60, 60)   # 6 novas tentativas (as Fases 2/3 usam llm_max_retries=6)

NOMES = {
    "AAPL": "Apple", "MSFT": "Microsoft", "GOOGL": "Alphabet (Google)", "AMZN": "Amazon",
    "NVDA": "Nvidia", "META": "Meta", "TSLA": "Tesla",
}


class CotaDiariaEsgotada(RuntimeError):
    """O limite DIARIO do Gemini acabou: nao adianta tentar de novo hoje."""


# ------------------------------------------------------------------- prompt
def carregar_prompt(caminho=ARQUIVO_PROMPT):
    """
    Le o prompt de sistema. A primeira linha "VERSAO: ..." nao vai para o modelo: ela so
    da nome a versao (gravada em cada decisao, junto com um codigo do texto).
    Devolve {"texto", "versao", "sha"}.
    """
    caminho = Path(caminho)
    try:
        bruto = caminho.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise FileNotFoundError(
            f"Nao encontrei o arquivo do prompt: {caminho}. Ele precisa ficar na mesma "
            "pasta do executar_fase1.py.") from None
    linhas = bruto.replace("\r\n", "\n").split("\n")
    versao = "sem_versao"
    if linhas and linhas[0].strip().upper().startswith("VERSAO:"):
        versao = linhas[0].split(":", 1)[1].strip() or "sem_versao"
        linhas = linhas[1:]
    texto = "\n".join(linhas).strip()
    if not texto:
        raise ValueError(f"O arquivo {caminho.name} esta vazio.")
    sha = hashlib.sha256(texto.encode("utf-8")).hexdigest()[:12]
    return {"texto": texto, "versao": versao, "sha": sha}


# ----------------------------------------------------------------- mensagem
def _data_ny(ts):
    t = pd.Timestamp(ts)
    if t.tzinfo is not None:
        t = t.tz_convert("America/New_York")
    return t.strftime("%Y-%m-%d")


def _tabela(barras):
    linhas = ["data         abertura   máxima   mínima  fechamento  volume(milhões)"]
    for ts, b in barras.iterrows():
        linhas.append(
            f"{_data_ny(ts)}  {b['open']:9.2f}  {b['high']:7.2f}  {b['low']:7.2f}"
            f"  {b['close']:10.2f}  {b['volume'] / 1e6:15.1f}")
    return "\n".join(linhas)


def _texto_posicao(posicao, pregoes):
    if not posicao or not posicao.get("qty"):
        return "nenhuma (0 ações)"
    unidade = "ação" if posicao["qty"] == 1 else "ações"
    texto = (f"{posicao['qty']:g} {unidade}, preço médio de entrada "
             f"US$ {posicao['preco_medio']:.2f}")
    atual = posicao.get("preco_atual")
    if atual and posicao.get("preco_medio"):
        texto += f", resultado atual {(atual / posicao['preco_medio'] - 1) * 100:+.2f}%"
    if pregoes is None:
        texto += ", aberta há um número desconhecido de pregões"
    else:
        texto += f", aberta há {pregoes} pregão(ões) (contando o dia da compra)"
        if pregoes >= HORIZONTE:
            texto += (f" -> completou o prazo de {HORIZONTE} pregões: reavalie explicitamente "
                      "se mantém ou encerra")
    return texto


def montar_mensagem(dados, contexto):
    """
    Mensagem de usuario com as tabelas de TODAS as acoes.

    dados    : {simbolo: {"barras": DataFrame, "posicao": dict ou None,
                          "pregoes": int ou None, "premercado": dict ou None}}
               premercado = {"preco", "hora", "variacao"} (so na etapa da manha)
    contexto : {"data", "etapa", "caixa", "valor_compra", "mercado_aberto"} e, se houver,
               "licao" = bloco da autoavaliacao semanal (licao_semanal.py), que entra logo
               depois do cabecalho
    """
    simbolos = list(dados)
    if set(simbolos) == set(NOMES):
        grupo = ("as 7 Magníficas (Apple, Microsoft, Alphabet, Amazon, Nvidia, Meta e "
                 "Tesla)")
    else:
        grupo = ", ".join(simbolos)
    abertas = sum(1 for item in dados.values() if (item.get("posicao") or {}).get("qty"))
    cabecalho = [
        f"Data da análise: {contexto['data']} (horário de Nova York).",
        f"Grupo de ações: {grupo}.",
        f"Carteira: caixa disponível US$ {contexto['caixa']:,.2f}; posições abertas: "
        f"{abertas}. Cada nova compra usa cerca de US$ {contexto['valor_compra']:,.0f} em "
        "ações inteiras.",
    ]
    if contexto.get("etapa") == "manha":
        cabecalho.append("Esta análise é feita antes da abertura do mercado: cada ação traz "
                         "também o último negócio registrado na IEX fora do pregão "
                         "(pós-mercado do dia anterior ou pré-mercado de hoje).")
    if contexto.get("mercado_aberto"):
        cabecalho.append("Atenção: o mercado está aberto agora; a última linha de cada "
                         "tabela é o pregão de hoje ainda em andamento (dados parciais).")
    blocos = ["\n".join(cabecalho)]
    if contexto.get("licao"):
        blocos.append(contexto["licao"])

    for simbolo, item in dados.items():
        recentes = item["barras"].tail(N_PREGOES_MOSTRADOS)
        ultimo = float(recentes["close"].iloc[-1])
        linhas = [f"=== {simbolo} ({NOMES.get(simbolo, simbolo)}) ===",
                  f"Preço mais recente (último fechamento): US$ {ultimo:.2f}"]
        pm = item.get("premercado")
        if pm and pm.get("preco"):
            linhas.append(f"Último negócio fora do pregão (IEX): US$ {pm['preco']:.2f}"
                          + (f" ({pm['hora']} de Nova York)" if pm.get("hora") else "")
                          + (f", variação de {pm['variacao']:+.2f}% desde o fechamento"
                             if pm.get("variacao") is not None else ""))
        linhas.append(f"Posição atual: {_texto_posicao(item.get('posicao'), item.get('pregoes'))}")
        linhas.append(f"Histórico diário (últimos {len(recentes)} pregões, do mais antigo "
                      f"para o mais recente):\n{_tabela(recentes)}")
        blocos.append("\n".join(linhas))

    blocos.append(f"Analise as {len(dados)} ações em conjunto e informe sua decisão para "
                  "cada uma.")
    return "\n\n".join(blocos)


# ----------------------------------------------------------------- resposta
def _preco(valor):
    try:
        preco = float(valor)
    except (TypeError, ValueError):
        return None
    return preco if preco > 0 else None


def _carregar_json(bruto):
    texto = (bruto or "").strip()
    if texto.startswith("```"):
        texto = texto.strip("`")
        if texto.lower().startswith("json"):
            texto = texto[4:]
        texto = texto.strip()
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        inicio, fim = texto.find("{"), texto.rfind("}")
        if inicio != -1 and fim > inicio:
            try:
                return json.loads(texto[inicio:fim + 1])
            except json.JSONDecodeError:
                pass
        raise ValueError("a resposta do modelo nao e um JSON valido") from None


def _normalizar(entrada):
    """Valida a decisao de uma acao; devolve None se estiver inutilizavel."""
    try:
        acao = str(entrada["action"]).strip().upper()
        if acao not in ("BUY", "SELL", "HOLD"):
            return None
        confianca = min(1.0, max(0.0, float(entrada.get("confidence", 0))))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    prazo = entrada.get("time_horizon")
    prazo = str(prazo).strip() if prazo not in (None, "") else None
    if prazo and prazo.lower() in ("null", "none"):
        prazo = None
    return {
        "acao": acao,
        "confianca": confianca,
        "stop": _preco(entrada.get("stop_loss")),
        "alvo": _preco(entrada.get("take_profit")),
        "prazo": prazo,
        "justificativa": str(entrada.get("reasoning", "")).strip(),
    }


def ler_resposta(bruto, simbolos):
    """
    -> {"analise": str, "decisoes": {simbolo: decisao ou None}}
    Acoes esquecidas ou com resposta invalida ficam None (nenhuma ordem para elas).
    """
    carga = _carregar_json(bruto)
    if isinstance(carga, list):
        carga = {"analysis": "", "decisions": carga}
    if not isinstance(carga, dict) or not isinstance(carga.get("decisions"), list):
        raise ValueError("o JSON da resposta nao tem a lista 'decisions'")
    decisoes = {s: None for s in simbolos}
    for entrada in carga["decisions"]:
        if not isinstance(entrada, dict):
            continue
        simbolo = str(entrada.get("symbol", "")).upper().strip()
        if simbolo in decisoes and decisoes[simbolo] is None:
            decisoes[simbolo] = _normalizar(entrada)
    return {"analise": str(carga.get("analysis") or "").strip(), "decisoes": decisoes}


# ------------------------------------------------------------------- Gemini
def _codigo(erro):
    codigo = getattr(erro, "code", None)
    try:
        return int(codigo)
    except (TypeError, ValueError):
        return None


def _passageiro(erro):
    if _codigo(erro) in ERROS_PASSAGEIROS:
        return True
    texto = f"{type(erro).__name__} {erro}".lower()
    return any(m in texto for m in ("timeout", "timed out", "connection", "remotedisconnected",
                                    "temporarily"))


def criar_chamador_gemini(chave, modelo, esperas=ESPERAS, dormir=time.sleep, aviso=print):
    """
    Devolve chamar(sistema, mensagem) -> (texto, uso). Faz UMA chamada ao Gemini, com
    novas tentativas so em erro passageiro. Limite DIARIO esgotado -> CotaDiariaEsgotada.
    uso = {"chamadas", "erros", "erros_429", "tokens_entrada", "tokens_saida",
           "modelo_versao"}
    """
    from google import genai
    from google.genai import types

    cliente = genai.Client(api_key=chave, http_options=types.HttpOptions(timeout=600_000))

    def chamar(sistema, mensagem):
        # So o FORMATO da resposta e fixado (JSON). Temperatura e "thinking" ficam no
        # padrao do Gemini, como nas Fases 2 e 3.
        config = types.GenerateContentConfig(system_instruction=sistema,
                                             response_mime_type="application/json")
        uso = {"chamadas": 0, "erros": 0, "erros_429": 0, "tokens_entrada": 0,
               "tokens_saida": 0, "modelo_versao": ""}
        for n in range(len(esperas) + 1):
            try:
                resposta = cliente.models.generate_content(
                    model=modelo, contents=mensagem, config=config)
            except Exception as erro:  # noqa: BLE001
                uso["erros"] += 1
                if _codigo(erro) == 429 or "resource_exhausted" in str(erro).lower():
                    uso["erros_429"] += 1
                if cota_diaria_esgotada(erro):
                    raise CotaDiariaEsgotada(str(erro)) from erro
                if not _passageiro(erro) or n == len(esperas):
                    erro.uso_gemini = uso
                    raise
                aviso(f"   Gemini ocupado ({_codigo(erro) or type(erro).__name__}). Nova "
                      f"tentativa em {esperas[n]} s... ({n + 1}/{len(esperas)})")
                dormir(esperas[n])
                continue
            meta = getattr(resposta, "usage_metadata", None)
            uso["chamadas"] += 1
            uso["tokens_entrada"] = int(getattr(meta, "prompt_token_count", 0) or 0)
            # saida = texto + "pensamento" (como o contador das Fases 2 e 3)
            uso["tokens_saida"] = (int(getattr(meta, "candidates_token_count", 0) or 0)
                                   + int(getattr(meta, "thoughts_token_count", 0) or 0))
            uso["modelo_versao"] = str(getattr(resposta, "model_version", "") or "")
            return resposta.text or "", uso
        raise RuntimeError("tentativas esgotadas")  # nao chega aqui

    return chamar


# --------------------------------------------------------------- interface
def analisar(dados, contexto, chamador, prompt=None):
    """
    Monta a mensagem, chama o modelo UMA vez e le a resposta.
    Devolve {"analise", "decisoes", "sistema", "mensagem", "resposta_bruta", "uso",
             "prompt_versao", "prompt_sha"}.
    Levanta excecao se a chamada falhar ou a resposta for ilegivel (a rodada nao opera).
    """
    prompt = prompt or carregar_prompt()
    mensagem = montar_mensagem(dados, contexto)
    try:
        bruto, uso = chamador(prompt["texto"], mensagem)
    except Exception as erro:  # noqa: BLE001
        erro.mensagem_enviada = mensagem
        raise
    try:
        lido = ler_resposta(bruto, list(dados))
    except ValueError as erro:
        erro.uso_gemini = uso
        erro.resposta_bruta = bruto
        erro.mensagem_enviada = mensagem
        raise
    lido.update(sistema=prompt["texto"], mensagem=mensagem, resposta_bruta=bruto, uso=uso,
                prompt_versao=prompt["versao"], prompt_sha=prompt["sha"])
    return lido

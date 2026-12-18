"""
FASE 1 - VERIFICADOR: confere chaves e conexoes ANTES de rodar (igual ao das Fases 2 e 3).

    verificar_tudo.bat      (ou:  python verificar_tudo.py)

Nao analisa nada e nao envia ordens. Faz so: ler o .env, consultas a conta Alpaca da
Fase 1 e uma pergunta minima ao Gemini (1 chamada do limite diario). Mostra [OK],
[AVISO] ou [FALHA], e o que fazer. As chaves NUNCA aparecem na tela.

  [OK]    funcionando
  [AVISO] nao impede de rodar (e uma recomendacao)
  [FALHA] precisa ser corrigido antes de rodar
"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

PASTA = Path(__file__).resolve().parent

for _fluxo in (sys.stdout, sys.stderr):
    try:
        _fluxo.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

from comum import (  # noqa: E402
    ATIVOS_PADRAO,
    chave_gemini,
    esconder_chaves,
    linhas_antigas_no_env,
    preparar_ambiente,
    vazia,
)

OK, AVISO, FALHA = "OK", "AVISO", "FALHA"
MODELO_PADRAO = "gemini-3.5-flash-lite"
LINK_GEMINI = "https://aistudio.google.com/apikey"


def _erro_curto(erro, limite=300):
    return f"{type(erro).__name__}: {esconder_chaves(str(erro))[:limite]}"


def _e_problema_de_rede(erro):
    t = f"{type(erro).__name__} {erro}".lower()
    return any(m in t for m in ("getaddrinfo", "name resolution", "nameresolution",
                                "name or service", "connectionerror", "max retries",
                                "timed out", "timeout", "connection", "proxy"))


def _gemini_padrao(modelo):
    """Uma pergunta minima ao modelo, com o MESMO cliente que o programa usa."""
    from google import genai
    from google.genai import types

    cliente = genai.Client(api_key=chave_gemini(),
                           http_options=types.HttpOptions(timeout=120_000))
    resposta = cliente.models.generate_content(model=modelo,
                                               contents="Reply with the single word: ok")
    versao = getattr(resposta, "model_version", "") or ""
    return (resposta.text or "")[:60], versao


def contexto_padrao():
    return SimpleNamespace(gemini=_gemini_padrao, python=sys.version_info, pasta=PASTA)


class Relatorio:
    def __init__(self, imprimir=True):
        self.itens, self.imprimir = [], imprimir

    def add(self, nivel, titulo, detalhe="", dica=""):
        self.itens.append((nivel, titulo, detalhe, dica))
        if self.imprimir:
            print(f"[{nivel}] {titulo}" + (f" - {detalhe}" if detalhe else ""))
            if dica:
                for linha in dica.split("\n"):
                    print(f"        -> {linha}")

    def contar(self, nivel):
        return sum(1 for i in self.itens if i[0] == nivel)


def checar_python_e_pacotes(rel, ctx):
    v = ctx.python
    if (v[0], v[1]) < (3, 10):
        rel.add(FALHA, "Python", f"{v[0]}.{v[1]}.{v[2]} (precisa 3.10 ou mais novo)")
    else:
        rel.add(OK, "Python", f"{v[0]}.{v[1]}.{v[2]}")
    for modulo, nome, pip in (("google.genai", "google-genai", "google-genai"),
                              ("alpaca", "alpaca-py", "alpaca-py"),
                              ("pandas", "pandas", "pandas"),
                              ("dotenv", "python-dotenv", "python-dotenv"),
                              ("pytz", "pytz", "pytz")):
        try:
            mod = __import__(modulo, fromlist=["__version__"])
            rel.add(OK, nome, str(getattr(mod, "__version__", "") or "instalado"))
        except ImportError:
            rel.add(FALHA, nome, "nao instalado",
                    f"No CMD, dentro da pasta Fase 1:  venv\\Scripts\\python.exe -m pip install {pip}")


def checar_pastas(rel, ctx):
    pasta = ctx.pasta
    if not (pasta / ".env").is_file():
        rel.add(FALHA, "Arquivo .env", "nao existe nesta pasta",
                "Copie .env.example para .env e preencha as chaves (veja o LEIA_ME.txt).")
    else:
        rel.add(OK, "Arquivo .env", "encontrado")
    for nome in ("resultados", "cache", "logs"):
        try:
            alvo = pasta / nome
            alvo.mkdir(exist_ok=True)
            teste = alvo / ".teste_escrita"
            teste.write_text("ok", encoding="utf-8")
            teste.unlink()
        except OSError as erro:
            rel.add(FALHA, f"Pasta {nome}", f"nao consigo escrever: {_erro_curto(erro)}")
            return
    rel.add(OK, "Pastas de trabalho", "resultados, cache e logs gravaveis")


def checar_prompt(rel):
    try:
        from agente import carregar_prompt
        p = carregar_prompt()
        rel.add(OK, "Prompt basico", f"versao {p['versao']} | codigo {p['sha']}")
    except Exception as erro:  # noqa: BLE001
        rel.add(FALHA, "Prompt basico", _erro_curto(erro),
                "O arquivo prompt_basico.txt precisa estar na pasta Fase 1.")


def checar_chaves(rel):
    """Devolve o dicionario de quais chaves obrigatorias estao ok."""
    ok = {"GOOGLE_API_KEY": bool(chave_gemini())}
    if ok["GOOGLE_API_KEY"]:
        rel.add(OK, "Chave do Gemini", "preenchida (GOOGLE_API_KEY ou GEMINI_API_KEY)")
    else:
        rel.add(FALHA, "Chave do Gemini", "vazia ou ainda com o texto de exemplo",
                f"Use a mesma chave das Fases 2 e 3 (ou crie em {LINK_GEMINI}).")
    for nome, dica in (
        ("ALPACA_API_KEY", "No site da Alpaca, na conta PAPER da Fase 1: gerar chaves da API."),
        ("ALPACA_SECRET_KEY", "Aparece uma unica vez ao gerar as chaves; se perdeu, gere de novo."),
    ):
        if vazia(os.getenv(nome)):
            rel.add(FALHA, nome, "vazia ou ainda com o texto de exemplo", dica)
            ok[nome] = False
        else:
            rel.add(OK, nome, "preenchida")
            ok[nome] = True
    if ok.get("ALPACA_API_KEY") and not os.getenv("ALPACA_API_KEY", "").strip().startswith("PK"):
        rel.add(AVISO, "ALPACA_API_KEY",
                "nao comeca com PK (chaves da conta PAPER comecam com PK)",
                "Confira se nao colou a chave de uma conta real (AK).")
    if vazia(os.getenv("ALPACA_CONTA_ESPERADA")):
        rel.add(AVISO, "ALPACA_CONTA_ESPERADA", "vazia",
                "Para o --enviar ela e obrigatoria: rode o ensaio, veja o 'Numero' da conta, "
                "confira no site da Alpaca que e a conta da Fase 1 e copie para o .env.")
    else:
        rel.add(OK, "ALPACA_CONTA_ESPERADA", "preenchida")
    modelo = (os.getenv("MODELO_GEMINI") or MODELO_PADRAO).strip()
    if "latest" in modelo.lower():
        rel.add(AVISO, "MODELO_GEMINI", f"{modelo} e um apelido que muda de versao",
                f"As Fases 2 e 3 usam {MODELO_PADRAO}. Apague a linha MODELO_GEMINI do .env.")
    elif modelo != MODELO_PADRAO:
        rel.add(AVISO, "MODELO_GEMINI", f"{modelo} (as Fases 2 e 3 usam {MODELO_PADRAO})",
                "Se nao foi de proposito, apague a linha MODELO_GEMINI do .env.")
    else:
        rel.add(OK, "MODELO_GEMINI", f"{modelo} (o mesmo das Fases 2 e 3)")
    valor_env = (os.getenv("POSITION_SIZE_USD") or "").strip()
    if valor_env:
        try:
            valor = float(valor_env.replace(",", "."))
        except ValueError:
            valor = None
        if valor is None or valor <= 0:
            rel.add(FALHA, "POSITION_SIZE_USD", f"valor invalido: {valor_env!r}",
                    "Use so o numero, por exemplo  POSITION_SIZE_USD=1000  (ou apague a linha).")
        elif valor != 1000:
            rel.add(AVISO, "POSITION_SIZE_USD", f"esta em US$ {valor:,.0f} (o combinado e 1000)",
                    "Se nao foi de proposito, apague a linha ou troque para 1000 no .env.")
        else:
            rel.add(OK, "POSITION_SIZE_USD", "US$ 1.000 por compra")
    else:
        rel.add(OK, "POSITION_SIZE_USD", "padrao: US$ 1.000 por compra (igual as Fases 2 e 3)")
    condicao = (os.getenv("CONDICAO") or "C1_basico").strip()
    if condicao != "C1_basico":
        rel.add(AVISO, "CONDICAO", f"{condicao} (o rotulo da Fase 1 e C1_basico)",
                "Se nao foi de proposito, apague a linha CONDICAO do .env.")
    antigas = linhas_antigas_no_env()
    if antigas:
        rel.add(AVISO, "Linhas antigas no .env", ", ".join(antigas) + " (sao ignoradas)",
                "Sao da versao anterior da Fase 1. Pode apaga-las do .env (veja o LEIA_ME.txt).")
    return ok


def checar_alpaca(rel, Corretora):
    try:
        corretora = Corretora()
        conta = corretora.conta()
    except Exception as erro:  # noqa: BLE001
        texto = _erro_curto(erro)
        dica = ("Confira as DUAS chaves da conta PAPER da Fase 1 (sem espacos sobrando)."
                if any(m in texto.lower() for m in ("unauthorized", "forbidden", "401", "403"))
                else "Veja a mensagem acima; se for de rede, confira a internet.")
        rel.add(FALHA, "Alpaca - conexao", texto, dica)
        return
    rel.add(OK, "Alpaca - conexao", f"conta {conta['numero']} | status {conta['status']} | "
            f"caixa US$ {conta['caixa']:,.2f} | patrimonio US$ {conta['patrimonio']:,.2f}")
    esperada = (os.getenv("ALPACA_CONTA_ESPERADA") or "").strip()
    if esperada and esperada != conta["numero"]:
        rel.add(FALHA, "Alpaca - conta esperada",
                f"as chaves sao da conta {conta['numero']}, mas o .env espera {esperada}",
                "Chaves de outra conta (outra fase?). Troque as chaves ou o numero esperado.")
    elif esperada:
        rel.add(OK, "Alpaca - conta esperada", "confere com o .env")
    if conta["bloqueada"] or conta["status"].upper() != "ACTIVE":
        rel.add(FALHA, "Alpaca - situacao da conta", f"status {conta['status']}, bloqueada="
                f"{conta['bloqueada']}", "Veja a conta no site da Alpaca.")
    try:
        posicoes = corretora.posicoes()
        rel.add(OK if not posicoes else AVISO, "Alpaca - posicoes",
                ", ".join(f"{s} {p['qty']:g}" for s, p in posicoes.items())
                if posicoes else "nenhuma posicao aberta",
                "" if not posicoes else
                "Se forem de TESTES, feche-as no site da Alpaca antes da coleta oficial.")
    except Exception as erro:  # noqa: BLE001
        rel.add(FALHA, "Alpaca - posicoes", _erro_curto(erro))
    try:
        relogio = corretora.relogio()
        rel.add(OK, "Alpaca - relogio do mercado", "ABERTO agora" if relogio["aberto"]
                else "fechado agora")
    except Exception as erro:  # noqa: BLE001
        rel.add(AVISO, "Alpaca - relogio do mercado", _erro_curto(erro))
    try:
        barras = corretora.barras_diarias(list(ATIVOS_PADRAO))
        curtas = [s for s in ATIVOS_PADRAO if s not in barras or len(barras[s]) < 20]
        if curtas:
            rel.add(AVISO, "Alpaca - candles das 7 acoes",
                    f"menos de 20 pregoes para: {', '.join(curtas)}")
        else:
            rel.add(OK, "Alpaca - candles das 7 acoes", "20 pregoes ou mais para todas (IEX)")
    except Exception as erro:  # noqa: BLE001
        rel.add(FALHA, "Alpaca - candles das 7 acoes", _erro_curto(erro))
    sem_preco = []
    for ativo in ATIVOS_PADRAO:
        try:
            if not corretora.ultimo_preco(ativo):
                sem_preco.append(ativo)
        except Exception:  # noqa: BLE001
            sem_preco.append(ativo)
    if sem_preco:
        rel.add(FALHA, "Alpaca - precos das 7 acoes", f"sem preco para: {', '.join(sem_preco)}",
                "Sem preco de referencia o programa nao compra. Tente de novo mais tarde.")
    else:
        rel.add(OK, "Alpaca - precos das 7 acoes", "ultimo fechamento obtido para todas")
    try:
        preco, momento = corretora.preco_recente(ATIVOS_PADRAO[0])
        rel.add(OK, "Alpaca - ultimo negocio fora do pregao",
                f"{ATIVOS_PADRAO[0]} US$ {preco:,.2f} em {momento}")
    except Exception as erro:  # noqa: BLE001
        rel.add(AVISO, "Alpaca - ultimo negocio fora do pregao", _erro_curto(erro),
                "Sem ele a checagem da manha mantem a decisao da noite.")
    try:
        import pandas as pd
        hoje = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
        pregao = corretora.dia_de_pregao(hoje)
        rel.add(OK, "Alpaca - calendario", f"{hoje} (Nova York) "
                + ("e dia de pregao" if pregao else "NAO e dia de pregao (fim de semana/feriado)"))
    except Exception as erro:  # noqa: BLE001
        rel.add(AVISO, "Alpaca - calendario", _erro_curto(erro),
                "Sem o calendario o --enviar se recusa a enviar (use --forcar se precisar).")


def checar_gemini(rel, ctx):
    modelo = (os.getenv("MODELO_GEMINI") or MODELO_PADRAO).strip()
    try:
        texto, versao = ctx.gemini(modelo)
        rel.add(OK, "Gemini", f"modelo {modelo} respondeu ({texto.strip()[:20] or 'vazio'})"
                + (f" | versao {versao}" if versao else ""))
    except Exception as erro:  # noqa: BLE001
        texto = _erro_curto(erro)
        baixo = texto.lower()
        if _e_problema_de_rede(erro):
            dica = "Parece problema de internet/rede (ou bloqueio). Tente de novo."
        elif any(m in baixo for m in ("api_key_invalid", "api key not valid", "401", "403",
                                      "permission", "unauthenticated")):
            dica = f"A chave do Gemini parece invalida. Use a das Fases 2 e 3 ou crie em {LINK_GEMINI}."
        elif any(m in baixo for m in ("404", "not found", "not supported")):
            dica = (f"O Gemini nao aceitou o nome do modelo '{modelo}'. Confira MODELO_GEMINI "
                    "no .env (apague a linha para usar o padrao).")
        elif any(m in baixo for m in ("429", "quota", "resource_exhausted", "resourceexhausted")):
            dica = ("Limite do Gemini atingido. Espere alguns minutos; se for o limite do dia, "
                    "ele zera a meia-noite do horario do Pacifico (EUA).")
        else:
            dica = "Veja a mensagem acima."
        rel.add(FALHA, "Gemini", texto, dica)


def verificar(ctx=None, Corretora=None, imprimir=True):
    """Roda todas as checagens e devolve o Relatorio."""
    ctx = ctx or contexto_padrao()
    rel = Relatorio(imprimir)
    if imprimir:
        print("=== FASE 1 - verificacao de chaves e conexoes ===\n")
    checar_python_e_pacotes(rel, ctx)
    checar_pastas(rel, ctx)
    checar_prompt(rel)
    chaves = checar_chaves(rel)
    if Corretora is None:
        try:
            from corretora import Corretora
        except ImportError:
            Corretora = None
    if chaves.get("ALPACA_API_KEY") and chaves.get("ALPACA_SECRET_KEY") and Corretora:
        checar_alpaca(rel, Corretora)
    else:
        rel.add(AVISO, "Alpaca - conexao", "pulada (chaves ou biblioteca faltando)")
    if chaves.get("GOOGLE_API_KEY"):
        checar_gemini(rel, ctx)
    else:
        rel.add(AVISO, "Gemini", "pulado (falta a chave)")
    return rel


def main():
    preparar_ambiente(PASTA)
    rel = verificar()
    falhas, avisos = rel.contar(FALHA), rel.contar(AVISO)
    print("\n" + "=" * 60)
    print(f"Resultado: {rel.contar(OK)} OK | {avisos} aviso(s) | {falhas} falha(s)")
    if falhas:
        print("Corrija as linhas [FALHA] acima e rode este verificador de novo.")
        return 1
    print("Nada impede o ENSAIO:  rodar_fase1.bat")
    if any(i[1] == "ALPACA_CONTA_ESPERADA" and i[0] == AVISO for i in rel.itens):
        print("Para o --enviar falta preencher ALPACA_CONTA_ESPERADA no .env (veja acima).")
    if avisos:
        print("Os [AVISO] nao impedem de rodar, mas leia cada um.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

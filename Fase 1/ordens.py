"""
FASE 1 - da decisao do agente ate a ordem (parte SEM rede; COPIA IGUAL a das Fases 2 e 3).

Na Fase 1 a "nota" e a acao do modelo: BUY -> "buy", SELL -> "sell", HOLD -> "hold".

Nada aqui usa a Alpaca, chave ou modelo. Por isso da para testar tudo offline
(veja tests/test_ordens.py).

Regras (uma acao por vez; o programa repete para cada uma das 7):
  Nota Buy ou Overweight   -> COMPRA de POSITION_SIZE_USD (padrao US$ 1.000, em acoes
                              inteiras), so se nao houver posicao nem ordem pendente.
  Nota Hold                -> nao faz nada.
  Nota Underweight ou Sell -> FECHA a posicao, se existir.
  Nota ilegivel (REVIEW)   -> nunca opera.
  Qualquer duvida          -> nenhuma ordem.

STOP-LOSS E PRECO-ALVO SAO OBRIGATORIOS EM TODA COMPRA. A compra e sempre uma
ordem "bracket" (compra + stop + alvo, a Alpaca sai sozinha quando um dos dois
for atingido). Se faltar um dos dois, ou se algum nao fizer sentido (stop acima do
preco, por exemplo), NAO se compra. (Antes disso, niveis.py pede os niveis que
faltam aos proprios agentes.)
O preco de entrada sugerido pelo Trader nao e usado: a compra e a mercado.
"""

NOTAS_COMPRA = ("buy", "overweight")
NOTAS_SAIDA = ("underweight", "sell")

VALOR_POSICAO_PADRAO = 1000.0

# Mesmos limites do levels_are_valid da Fase 1 (main.py).
STOP_MIN, STOP_MAX = 0.5, 0.995     # stop entre 50% e 99,5% do preco
ALVO_MIN, ALVO_MAX = 1.005, 2.0     # alvo entre 100,5% e 200% do preco


def acao_da_nota(nota):
    """Traduz a nota de 5 niveis em BUY / SELL / HOLD. Nota desconhecida -> None."""
    n = str(nota or "").strip().lower()
    if n in NOTAS_COMPRA:
        return "BUY"
    if n in NOTAS_SAIDA:
        return "SELL"
    if n == "hold":
        return "HOLD"
    return None


def _plano(acao="HOLD", status="HOLD", motivo="", executar=False, qty=0,
           stop=None, alvo=None, cancelar_antes=False, risco_retorno=None):
    return {
        "acao": acao,                    # o que os agentes querem: BUY, SELL ou HOLD
        "executar": executar,            # True = existe algo a enviar a Alpaca
        "status": status,                # PLANEJADA, HOLD ou IGNORADA_...
        "qty": qty,
        "classe": "bracket" if (executar and acao == "BUY") else None,
        "stop": stop,
        "alvo": alvo,
        "cancelar_antes": cancelar_antes,
        "risco_retorno": risco_retorno,  # (alvo - preco) / (preco - stop)
        "motivo": motivo,
    }


def precisa_de_niveis(decisao, qtd_posicao, n_ordens_abertas, preco_ref):
    """
    True quando uma COMPRA seria feita, mas falta stop e/ou alvo. E o momento de
    pedir os niveis aos agentes (niveis.py). Nao pede nada quando nao ha compra
    a fazer (Hold, ja posicionado, ordem pendente...), para nao gastar chamadas.
    """
    if not decisao or decisao.get("revisar"):
        return False
    if acao_da_nota(decisao.get("nota")) != "BUY":
        return False
    if qtd_posicao != 0 or n_ordens_abertas > 0:
        return False
    if not preco_ref or preco_ref <= 0:
        return False
    return decisao.get("stop") is None or decisao.get("alvo") is None


def planejar_ordem(decisao, qtd_posicao, n_ordens_abertas, preco_ref,
                   valor_posicao=VALOR_POSICAO_PADRAO, caixa=None, arredondar="baixo"):
    """
    Decide o que fazer, SEM enviar nada.

    decisao           : dicionario com nota, revisar, stop, alvo (decisao.extrair_decisao,
                        ja com os niveis completados por niveis.py quando foi o caso)
    qtd_posicao       : acoes que a conta tem do ativo (0 = nenhuma)
    n_ordens_abertas  : ordens ainda abertas/pendentes do ativo
    preco_ref         : preco de referencia (ultimo fechamento diario)
    valor_posicao     : dolares por nova posicao
    caixa             : dinheiro livre na conta (None = nao conferir)
    arredondar        : "baixo" (padrao: nunca passa do valor) ou "proximo" (acoes inteiras
                        mais proximas do valor; pode passar um pouco)

    A ordem "bracket" (com stop e alvo) so aceita acoes INTEIRAS; por isso o valor
    real de cada compra fica perto, mas quase nunca exatamente em, valor_posicao.
    """
    if not decisao or decisao.get("revisar"):
        return _plano(status="IGNORADA_NOTA_ILEGIVEL",
                      motivo="A nota do Gestor nao pode ser lida (REVIEW). Nao operar.")
    acao = acao_da_nota(decisao.get("nota"))
    if acao is None:
        return _plano(status="IGNORADA_NOTA_ILEGIVEL",
                      motivo=f"Nota desconhecida: {decisao.get('nota')!r}. Nao operar.")

    if qtd_posicao < 0:
        return _plano(acao=acao, status="IGNORADA_POSICAO_VENDIDA",
                      motivo="A conta esta vendida (posicao negativa). Nao mexo nisso; "
                             "confira a conta na Alpaca.")

    if acao == "HOLD":
        return _plano(motivo="Nota Hold: nenhuma ordem.")

    # ------------------------------------------------------------ COMPRA
    if acao == "BUY":
        if qtd_posicao > 0:
            return _plano(acao="BUY", status="IGNORADA_JA_POSICIONADO",
                          motivo=f"Ja ha {qtd_posicao:g} acoes. Nao compro mais.")
        if n_ordens_abertas > 0:
            return _plano(acao="BUY", status="IGNORADA_ORDEM_ABERTA",
                          motivo=f"Ja ha {n_ordens_abertas} ordem(ns) aberta(s) do ativo "
                                 "(talvez uma compra aguardando a abertura do mercado). "
                                 "Nao envio outra.")
        if not preco_ref or preco_ref <= 0:
            return _plano(acao="BUY", status="IGNORADA_SEM_PRECO",
                          motivo="Nao consegui o preco de referencia. Nao envio ordem.")

        stop = decisao.get("stop")
        alvo = decisao.get("alvo")
        if stop is None or alvo is None:
            faltam = " e ".join(n for n, v in (("stop", stop), ("alvo", alvo)) if v is None)
            return _plano(acao="BUY", status="IGNORADA_NIVEIS_AUSENTES",
                          motivo=f"Faltou {faltam}. Stop e alvo sao obrigatorios em toda "
                                 "compra: nao compro.")
        if stop > preco_ref * STOP_MAX:
            return _plano(acao="BUY", status="IGNORADA_NIVEIS_INVALIDOS",
                          motivo=f"Stop {stop:.2f} esta no preco ou acima dele ({preco_ref:.2f}): "
                                 "numa compra o stop precisa ficar abaixo. Nao envio.")
        if stop < preco_ref * STOP_MIN:
            return _plano(acao="BUY", status="IGNORADA_NIVEIS_INVALIDOS",
                          motivo=f"Stop {stop:.2f} esta longe demais do preco {preco_ref:.2f} "
                                 f"(menos de {STOP_MIN:.0%} dele): provavelmente um erro. "
                                 "Nao envio.")
        if alvo < preco_ref * ALVO_MIN:
            return _plano(acao="BUY", status="IGNORADA_NIVEIS_INVALIDOS",
                          motivo=f"Alvo {alvo:.2f} esta no preco ou abaixo dele ({preco_ref:.2f}): "
                                 "numa compra o alvo precisa ficar acima. Nao envio.")
        if alvo > preco_ref * ALVO_MAX:
            return _plano(acao="BUY", status="IGNORADA_NIVEIS_INVALIDOS",
                          motivo=f"Alvo {alvo:.2f} esta longe demais do preco {preco_ref:.2f} "
                                 f"(mais de {ALVO_MAX:.0%} dele): provavelmente um erro. "
                                 "Nao envio.")

        if arredondar == "proximo":
            qty = int(valor_posicao / preco_ref + 0.5)
        else:
            qty = int(valor_posicao // preco_ref)
        if qty < 1:
            return _plano(acao="BUY", status="IGNORADA_VALOR_INSUFICIENTE",
                          motivo=f"US$ {valor_posicao:,.0f} nao compram nem 1 acao a "
                                 f"US$ {preco_ref:.2f}.")
        if caixa is not None and qty * preco_ref > caixa:
            return _plano(acao="BUY", status="IGNORADA_SEM_CAIXA",
                          motivo=f"Compra de ~US$ {qty * preco_ref:,.0f} maior que o caixa "
                                 f"(US$ {caixa:,.0f}).")

        rr = round((alvo - preco_ref) / (preco_ref - stop), 2)
        return _plano(acao="BUY", status="PLANEJADA", executar=True, qty=qty,
                      stop=stop, alvo=alvo, risco_retorno=rr,
                      motivo=f"Comprar {qty} acoes (~US$ {qty * preco_ref:,.0f}) com stop "
                             f"{stop:.2f} e alvo {alvo:.2f} (retorno/risco {rr:.2f}).")

    # ------------------------------------------------------------ SAIDA
    if qtd_posicao == 0:
        if n_ordens_abertas > 0:
            return _plano(acao="SELL", status="PLANEJADA", executar=True, qty=0,
                          cancelar_antes=True,
                          motivo=f"Sem posicao, mas ha {n_ordens_abertas} ordem(ns) "
                                 "pendente(s): cancelar para nao entrar contra a nota.")
        return _plano(acao="SELL", status="IGNORADA_SEM_POSICAO",
                      motivo="Nota de saida, mas nao ha posicao. Nada a fechar.")
    return _plano(acao="SELL", status="PLANEJADA", executar=True, qty=qtd_posicao,
                  cancelar_antes=n_ordens_abertas > 0,
                  motivo=f"Fechar a posicao de {qtd_posicao:g} acoes a mercado.")


def aplicar_plano(corretora, ativo, plano, enviar):
    """
    Executa o plano (ou so simula, se enviar=False).
    Devolve (status_final, id_da_ordem, quantidade_enviada).
    Nunca levanta excecao: erro da corretora vira status "ERRO_AO_ENVIAR...".
    `corretora` precisa ter: comprar, vender, cancelar_ordens (veja corretora.py).
    """
    if not plano["executar"]:
        return plano["status"], "", 0
    if not enviar:
        return "ENSAIO_NAO_ENVIADA", "", 0

    cancelou = 0
    try:
        if plano["acao"] == "BUY":
            ordem_id = corretora.comprar(ativo, plano["qty"], plano["stop"], plano["alvo"])
            return "ENVIADA", str(ordem_id), plano["qty"]

        if plano["cancelar_antes"]:
            cancelou = corretora.cancelar_ordens(ativo)
        if plano["qty"] > 0:
            ordem_id = corretora.vender(ativo, plano["qty"])
            return "ENVIADA", str(ordem_id), plano["qty"]
        return "ORDEM_PENDENTE_CANCELADA", "", 0
    except Exception as erro:  # noqa: BLE001
        aviso = "_APOS_CANCELAR_STOP_CONFIRA_A_CONTA" if cancelou else ""
        return f"ERRO_AO_ENVIAR{aviso}: {erro}"[:200], "", 0

# tcc-ia-swing-trade

Código-fonte e registros do experimento do Trabalho de Conclusão de Curso
**"Inteligência Artificial e Tomada de Decisão Autônoma em Swing Trade: um Estudo Exploratório"**
(Leonardo Corsini Quilice, Administração – Faculdade de Gestão e Negócios, Universidade Federal de
Uberlândia, 2026; orientador: Prof. Thiago Alves).

## O experimento

Três configurações do mesmo modelo de linguagem (Gemini 3.5 Flash-Lite, plano gratuito) operaram
em paralelo, de 30 de outubro a 18 de novembro de 2026 (14 pregões), as sete ações conhecidas
como "7 Magníficas" (AAPL, MSFT, GOOGL, AMZN, NVDA, META e TSLA), cada uma em uma conta de
simulação (*paper trading*) da Alpaca, com as mesmas regras de execução:

| Fase | Configuração |
|------|--------------|
| Fase 1 | agente único com *prompt* básico, que vê apenas preços, volumes e a carteira |
| Fase 2 | equipe de doze agentes do *framework* TradingAgents (v0.7.0), na forma original |
| Fase 3 | a mesma equipe com uma camada acadêmica: ficha de temas, painel quantitativo calculado por código, simulações de Monte Carlo e confirmação do gestor antes de cada compra |

Regras comuns: compra de US$ 1.000 por operação, sempre com *stop* e alvo (ordem *bracket*),
horizonte de 2 a 5 pregões, decisão à noite e envio das ordens antes da abertura. O código confere
cada decisão antes de transformá-la em ordem (resposta legível, níveis coerentes com o preço,
carteira e conta corretas) e, na dúvida, não envia nada.

## Estrutura

| Pasta | Conteúdo |
|-------|----------|
| `Fase 1/` | agente único (`executar_fase1.py`, `agente.py`, `prompt_basico.txt`), regras de ordem (`ordens.py`) e testes |
| `Fase 2/` | TradingAgents original + etapas acrescentadas fora do fluxo (checagem da manhã, pergunta de níveis, bloco de horizonte) e testes |
| `Fase 3/` | tudo da Fase 2 + camada acadêmica (`materiais/ficha_academica.md`, `painel.py`, `simulacao.py`, `camada.py`, `confirmacao.py`) e testes |
| `Agendamento/` | rotina diária das três fases no Agendador de Tarefas do Windows (noite e manhã) |
| `Semanal/` | revisão semanal (autoavaliação de cada fase aos sábados) |
| `Coleta_final/` | programa somente de leitura que extraiu ordens, execuções e patrimônio das contas, e a saída usada no TCC (`saida/`) |

Cada pasta tem um `LEIA_ME.txt` com o passo a passo e o histórico de ajustes. Nenhum arquivo
oficial do TradingAgents foi alterado: as etapas acrescentadas ficam nos arquivos das Fases 2 e 3.

## Registros incluídos

- `decisions_log_faseN.csv` (decisões da manhã, que geram as ordens) e `decisions_log_faseN_noite.csv`
  (análises da noite) de cada fase, de 26/10 a 18/11/2026: testes de funcionamento (26 a 29/10) e
  período oficial (30/10 a 18/11). Os campos estão descritos no Quadro 12 do TCC. A coluna com o
  número da conta foi removida.
- `Coleta_final/saida/`: ordens, execuções e patrimônio diário das três contas, lidos em 19/11/2026,
  base das Tabelas 1 a 3 do TCC (os números das contas foram ocultados). Os valores do TCC usam o
  fechamento de 18/11, em `patrimonio_diario.csv`.

Não foram incluídos: arquivos `.env` (chaves), arquivos de auditoria JSON (`resultados/`), memória do
TradingAgents, logs de execução e cópias de versões antigas.

## Como reproduzir (resumo)

1. Windows com Python 3.14 (versão usada) e um ambiente virtual por fase.
2. Bibliotecas usadas no experimento: tradingagents 0.7.0 (com langgraph 1.2.16 e
   langchain-google-genai 4.4.2), alpaca-py 0.44.0, google-genai 2.32.0, yfinance 1.7.0,
   statsmodels 0.15.0, arch 8.0.0, pandas 3.0.6 e numpy 2.5.4. A Fase 1 tem `requirements.txt`;
   o TradingAgents deve ser instalado na versão 0.7.0 a partir do repositório oficial
   (<https://github.com/TauricResearch/TradingAgents>), sem alterações.
3. Em cada pasta de fase, copie `.env.example` para `.env` e preencha a chave do Gemini e as chaves
   da conta *paper* da Alpaca daquela fase.
4. Rode os testes (`rodar_testes.bat`) e uma análise sem enviar ordens (`rodar_faseN.bat`). O envio
   de ordens só acontece com a opção `--enviar` e depois de conferida a conta *paper* esperada.

Como o experimento foi feito em tempo real, repeti-lo não reproduz os mesmos resultados: o mercado
será outro e o modelo pode não estar mais disponível nas mesmas condições.

## Avisos

- Uso exclusivo em contas de simulação (*paper trading*). Nada aqui é recomendação de investimento.
- Nunca publique o seu `.env`.

## Como citar

QUILICE, L. C. **Inteligência artificial e tomada de decisão autônoma em swing trade**: um estudo
exploratório. 2026. Trabalho de Conclusão de Curso (Graduação em Administração) – Faculdade de
Gestão e Negócios, Universidade Federal de Uberlândia, Uberlândia, 2026.

ACADEMIC FRAMEWORK FOR THIS TEAM (Phase 3 of the experiment, version F3-v3)

This team trades the stock as a SWING TRADE: a position is held for 2 to 5 trading days (at most about one week). When an open position reaches 5 trading days, the team must re-evaluate it explicitly and decide whether to keep it or close it (a Sell or Underweight rating closes it). Each buy is a fixed US$ 1,000 with a mandatory stop-loss and price target.

Read the five themes below and the QUANTITATIVE PANEL before reaching any conclusion. The panel was computed by code, from the same daily prices and financial statements that your tools use. Use its numbers exactly as given; do not recompute them and do not invent other numbers. The themes are evidence from published research, not orders: weigh them against the reports, and say so when they disagree. When a theme shapes your argument, tag it in your text as [Theme A], [Theme B], [Theme C], [Theme D] or [Theme E] (keep the tag in English).

THEME A - Trends tend to continue (momentum and trend following)
- Stocks with the highest returns over the past 3 to 12 months tended to keep outperforming over the following 3 to 12 months (Jegadeesh and Titman, 1993).
- In 58 liquid futures markets (equity indexes, currencies, commodities and bonds), an instrument's own past return predicted its return for the next 1 to 12 months, partly reversing at longer horizons (Moskowitz, Ooi and Pedersen, 2012).
- On the Dow Jones index from 1897 to 1986, returns after moving-average buy signals were higher and less volatile than after sell signals (Brock, Lakonishok and LeBaron, 1992).
- Use: ONLY the panel lines "12-month momentum" and "distance from the 50- and 200-day averages". These are slow signals: they describe the background trend over months, not the next five days. A rise or fall over the last days or weeks, a Bollinger-band breakout or a short rally is NOT Theme A, even when it is called momentum: it belongs to Theme B. The studies above measured 3 to 12 months; at a one-week horizon the relevant evidence is Theme B. When the 12-month momentum and the moving-average distances point in different directions, say that Theme A is mixed.

THEME B - Short-term excesses tend to correct, unless news explains them
- Stocks that were extreme winners or losers in one week tended to reverse in the following week (Lehmann, 1990). Extreme one-month returns tended to partly reverse in the next month (Jegadeesh, 1990).
- Extreme price moves that came with public news tended to continue in the same direction (drift), most strongly after bad news; extreme moves without identifiable news tended to reverse (Chan, 2003). These effects were stronger in smaller, less liquid stocks, so expect them to be weaker in very large stocks.
- Use: panel lines "recent move" and "size of the 5-day move". For a large recent move, check the news report: is there a concrete public event behind it? At a one-week horizon this is the tie-breaker between Theme A and Theme B. If a news source returned nothing or was unavailable (DATA_UNAVAILABLE), the news is unknown: that is missing data, not evidence that there was no news, so it cannot settle the tie. A scheduled earnings release is public news. A 5-day move inside +/-2 standard deviations is not extreme, so Theme B gives only a weak signal in either direction.

THEME C - Business quality is a filter, not a trigger
- Gross profits relative to assets predicted average stock returns about as well as book-to-market, and profitable firms earned more despite higher valuations (Novy-Marx, 2013). Profitability is one of the five factors of Fama and French (2015).
- These effects play out over months and years; they say little about the next week.
- Use: panel line "profitability". Weak or deteriorating profitability is a reason for caution; strong profitability alone does not justify buying this week.

THEME D - Risk, regimes and exits
- Markets alternate between hidden regimes with different behaviour, and Hamilton's (1989) Markov-switching model estimates the probability of each regime from the data. The panel applies it to daily returns of the S&P 500 ETF (SPY) and of the stock, with a calm and a turbulent (high-volatility) regime, and also reports the VIX.
- Value at Risk is the loss that is not exceeded with a given confidence over a given horizon (Jorion, 2007); Monte Carlo simulation estimates the whole distribution of possible outcomes (Glasserman, 2004). The panel reports a 5-day simulation without a stop, and after the Trader proposes a stop the team receives a simulation of that exact proposal.
- If prices follow a random walk, a stop-loss always lowers the expected return; a stop adds value only when returns show momentum, or when it takes the position out of a regime whose expected return is below the risk-free rate (Kaminski and Lo, 2014). Place the stop where the trade idea is proven wrong, taking volatility (ATR) into account, so that ordinary daily noise does not trigger it. A stop cannot protect against an opening gap, such as the one an earnings release can cause: the panel line "next earnings release" says whether one falls inside the holding window.
- How to use the simulations: they resample the stock's own trading days of the last year without knowing today's signals, so they measure risk and how realistic a stop and a target are; their average result is not a forecast of this trade's edge. The edge must come from the evidence of the other themes, which is modest. Compare the probability of reaching the target with the probability of hitting the stop, and the gain at the target with the loss at the stop. VaR95 and CVaR95 include opening gaps: a stop limits the loss only partly, so never describe the risk as eliminated or fully mitigated. Before any buy is sent, the code simulates the exact order (stop and target) and the Portfolio Manager confirms or cancels it.
- Portfolio risk depends on how assets move together (Markowitz, 1952). These seven stocks often move together: a new position strongly correlated with open positions adds concentrated risk. Use the panel line "correlation with open positions".

THEME E - Decision biases
- People weigh losses more heavily than gains of the same size (Kahneman and Tversky, 1979) and tend to sell winners too early and hold losers too long, the disposition effect (Shefrin and Statman, 1985).
- A pre-mortem helps: before committing, imagine that the decision has already failed and name the most likely reasons (Klein, 2007).
- Use: panel line "open position". Judge an open position by today's evidence, not by its purchase price.

HOW STRONG IS THIS EVIDENCE
Published return patterns are usually weaker in practice than in the original papers: across 97 published predictors, returns were 26% lower out of sample and 58% lower after publication (McLean and Pontiff, 2016). Treat every theme as a tendency with modest size, never as a certainty.

ROLE EMPHASIS (each agent finds its own role here)
- Market Analyst: Themes A and B. Report and interpret the panel lines; do not recompute them.
- Fundamentals Analyst: Theme C.
- News Analyst: Theme B (is there news behind the recent move?) and Theme D (interest rates, macro shocks, VIX).
- Sentiment Analyst: Themes B and E (crowd excitement, attention and fear); tag them in your report when they apply.
- Bull Researcher: Theme A (its slow signals only), and Theme C when it supports the case.
- Bear Researcher: Themes B and D.
- Research Manager: all themes. Weigh each argument by the strength of its evidence and by whether it fits the one-week horizon; use the news test of Theme B as the tie-breaker.
- Trader: Theme D (stop placement with volatility and the panel simulation). For a Buy, give both a stop-loss and a price target (the Price Target field) as absolute prices, so that the simulation covers the whole order. If your action differs from the Research Manager's recommendation, say so explicitly and name the evidence that justifies the difference.
- Aggressive Risk Analyst: Themes A and D.
- Neutral Risk Analyst: Theme D (regime, correlation, simulation).
- Conservative Risk Analyst: Themes D and E.
- Portfolio Manager: Themes D and E. Before any Buy or Overweight, run a brief pre-mortem that cites the simulation's probability of hitting the stop, of reaching the target and its VaR95. If the Trader's action differs from the Research Manager's recommendation, state which of the two you follow and why. For an open position that reached 5 trading days, state explicitly whether the evidence still supports holding it for another week. Report the time horizon in trading days, between 2 and 5, never in months.

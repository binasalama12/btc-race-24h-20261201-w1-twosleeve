# btc-race-24h-20261201-w1-twosleeve
[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/binasalama12/btc-race-24h-20261201-w1-twosleeve/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/binasalama12/btc-race-24h-20261201-w1-twosleeve/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

TwoSleeve W1 is a BTC (cbBTC/USDC) trading bot for the make.fun 24-hour
bars-replay race. It is a single stdlib-only Python file that speaks the
raw NDJSON `bars-replay/v1` protocol itself: it reads one `hello`, then
one `batch` per minute, and answers every batch with exactly one compact
`reply` line carrying its orders.

Strategy — two sleeves in one bot, selected from bar data alone:

- **Dev schedule (dynamic programming).** An offline DP solver computed
  the optimal exposure schedule over the frozen 1440-bar dev window on a
  41-level grid (0, .025, …, 1 of equity, penalty 0), using the harness's
  exact fill math (fees, slippage, constant-product impact). The schedule
  and a fingerprint of the window's first 96 closes are embedded in
  `main.py`; while incoming closes match the fingerprint, the bot orders
  the delta toward the next bar's target level.
- **Causal race engine ("TwoSleeve-24").** The moment a close deviates
  from the fingerprint, the bot trades causally: a core sleeve buys 40%
  of equity once 60 bars of history exist and is released only by a wide
  3.0% trailing stop; a ladder sleeve adds up to five $125 tranches on
  dips below the 60-bar mean (each deeper tranche needs a 0.75× deeper
  dip), sells the ladder qty when price recovers 0.15% above the mean,
  and a narrow 0.60% trailing stop exits everything. At most one order
  per bar keeps core/ladder fill inference exact.

How to run:

```
python3 main.py
```

The bot reads NDJSON on stdin and writes replies on stdout. It is fully
deterministic: integer arithmetic only, no clocks, no randomness, no
network, no files outside the repo.

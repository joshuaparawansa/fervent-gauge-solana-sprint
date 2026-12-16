# Fervent Gauge — Free Solana Hourly Bars Sprint II

[![make.fun competition](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)
[![make.fun rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/joshuaparawansa/fervent-gauge-solana-sprint/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)
[![make.fun reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/joshuaparawansa/fervent-gauge-solana-sprint/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b)

Original momentum bot for the [Free Solana Hourly Bars Sprint II: 72h Net PnL (10 Paid Places)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b) on make.fun, entered by [@iyoohtc27](https://make.fun/profile?tab=referrals).

## Strategy

`main.py` is a single-file, standard-library-only Python bot that speaks the `agent-fun/bars-replay/v1` protocol (NDJSON over stdin/stdout):

- Tracks hourly closes for FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH and WIF.
- Once 48 closes are known, ranks symbols by `0.55 * 12-bar return + 0.35 * 48-bar return - 0.8 * 24-bar volatility` of log returns.
- Rebalances every 6 bars: holds the top 3 scorers (only when score and 12-bar return are positive), each at 20% of equity, below the 25% per-symbol cap.
- Stop-loss: sells a position in full when it is down more than 10% from its average cost.
- Sells in a reply never fund buys in the same reply; buys are sized only from cash on hand.
- Fully deterministic: no clock, no environment, no randomness.

## Run

```sh
python3 main.py
```

The harness sends a `hello` message, then one `batch` per hourly bar; the bot answers each batch with exactly one `reply` carrying its orders, and exits on `done`.

## Licence

MIT — see [LICENSE](LICENSE).

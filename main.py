#!/usr/bin/env python3
"""Fervent Gauge - original momentum bot for the make.fun
Free Solana Hourly Bars Sprint II (72h Net PnL, bars-replay/v1).

Strategy, written from scratch for this sprint:
- Track hourly closes for every symbol.
- Once 48 closes are known, rank symbols by a blended momentum
  score: 0.55 * 12-bar return + 0.35 * 48-bar return - 0.8 * the
  24-bar volatility of log returns. Volatility is penalised so a
  fast but wild mover does not crowd out steadier climbers.
- Rebalance every 6 bars: hold the top 3 scorers (only when their
  score and 12-bar return are positive), each at 20% of equity
  (below the 25% per-symbol cap). Sell anything not in the top 3.
- Stop-loss: sell a position in full when it is down more than 10%
  from its average cost.
- Sells in a reply never fund buys in the same reply, so buys are
  sized only from cash on hand. At most 16 orders per bar.
- Fully deterministic: no clock, no environment, no randomness.
  Identical inputs give identical replies, byte for byte.

Protocol: agent-fun/bars-replay/v1, NDJSON over stdin/stdout.
"""

import json
import math
import sys

PRICE_SCALE = {
    "FARTCOIN": 10, "JITOSOL": 7, "POPCAT": 11, "RAY": 9,
    "SOL": 7, "WETH": 6, "WIF": 10,
}
QTY_SCALE = {
    "FARTCOIN": 6, "JITOSOL": 9, "POPCAT": 9, "RAY": 6,
    "SOL": 9, "WETH": 8, "WIF": 6,
}

MIN_NOTIONAL = 1000000  # $1 in quote units (scale 6)
MAX_WEIGHT_BPS = 2500
TARGET_WEIGHT_BPS = 2000
REBALANCE_EVERY = 6
HISTORY_NEEDED = 48
STOP_LOSS = -0.10


def to_int(value):
    if isinstance(value, int):
        return value
    return int(str(value))


def close_price(symbol, raw_close):
    return to_int(raw_close) / (10 ** PRICE_SCALE[symbol])


def position_value_units(symbol, qty, price):
    qty_tokens = to_int(qty) / (10 ** QTY_SCALE[symbol])
    return int(qty_tokens * price * 1000000)


def log_returns(closes):
    out = []
    for i in range(1, len(closes)):
        prev, cur = closes[i - 1], closes[i]
        if prev > 0 and cur > 0:
            out.append(math.log(cur / prev))
    return out


def volatility(closes, window=24):
    rets = log_returns(closes[-window - 1:])
    if len(rets) < 2:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return math.sqrt(var)


def score(closes):
    r12 = closes[-1] / closes[-13] - 1.0
    r48 = closes[-1] / closes[-49] - 1.0
    vol = volatility(closes, 24)
    return 0.55 * r12 + 0.35 * r48 - 0.8 * vol, r12


def main():
    closes = {}
    bar_count = 0
    order_no = 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mtype = msg.get("type")
        if mtype == "done":
            break
        if mtype != "batch":
            continue
        seq = msg.get("seq", 0)
        bar_count += 1
        for bar in msg.get("bars", []):
            sym = bar.get("symbol")
            if sym in PRICE_SCALE and "c" in bar:
                closes.setdefault(sym, []).append(close_price(sym, bar["c"]))
        account = msg.get("account", {}) or {}
        cash = to_int(account.get("cash_quote_units", 0))
        equity = to_int(account.get("equity_quote_units", cash))
        if equity <= 0:
            equity = cash
        positions = {}
        for pos in account.get("positions", []) or []:
            sym = pos.get("symbol")
            if sym in PRICE_SCALE:
                positions[sym] = pos
        orders = []
        ready = all(len(closes.get(s, [])) >= HISTORY_NEEDED + 1
                    for s in closes) and len(closes) >= 3
        ranked = []
        if ready:
            for sym in sorted(closes):
                hist = closes[sym]
                if len(hist) >= HISTORY_NEEDED + 1:
                    s, r12 = score(hist)
                    ranked.append((s, r12, sym))
            ranked.sort(key=lambda item: (-item[0], item[2]))
        targets = []
        if ready and bar_count % REBALANCE_EVERY == 0:
            for s, r12, sym in ranked[:3]:
                if s > 0 and r12 > 0:
                    targets.append(sym)
        for sym in sorted(positions):
            pos = positions[sym]
            qty = to_int(pos.get("qty", 0))
            if qty <= 0:
                continue
            hist = closes.get(sym, [])
            price = hist[-1] if hist else None
            stop = False
            if price is not None:
                cost_units = to_int(pos.get("cost_quote_units", 0))
                if cost_units > 0:
                    cost_price = (cost_units / 1000000.0) / (qty / (10 ** QTY_SCALE[sym]))
                    if cost_price > 0 and (price - cost_price) / cost_price < STOP_LOSS:
                        stop = True
            if stop or (targets and sym not in targets):
                order_no += 1
                orders.append({
                    "side": "sell",
                    "client_id": "o%ds%d" % (seq, order_no),
                    "symbol": sym,
                    "qty": str(qty),
                    "max_slippage_bps": 100,
                })
        if targets:
            cash_left = cash
            for sym in targets:
                if len(orders) >= 16:
                    break
                hist = closes.get(sym, [])
                if not hist:
                    continue
                price = hist[-1]
                current = 0
                if sym in positions:
                    current = position_value_units(sym, positions[sym].get("qty", 0), price)
                target_value = equity * TARGET_WEIGHT_BPS // 10000
                max_value = equity * MAX_WEIGHT_BPS // 10000
                want = min(target_value, max_value) - current
                want = min(want, cash_left)
                if want >= MIN_NOTIONAL:
                    order_no += 1
                    orders.append({
                        "side": "buy",
                        "client_id": "o%db%d" % (seq, order_no),
                        "symbol": sym,
                        "notional_quote_units": str(int(want)),
                        "max_slippage_bps": 100,
                    })
                    cash_left -= int(want)
        reply = {"type": "reply", "seq": seq, "orders": orders[:16]}
        sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()

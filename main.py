"""Deterministic paper-trading bot for the solana-bars-1h template.

Strategy (designed and tuned only on the kit's published dev window plus
block-bootstrap / mirrored variations of it, never on the final window,
which does not exist yet when entries close):

* Every 24 bars, starting after the first 3 bars, score each symbol by a
  volatility-adjusted momentum z-score blended over 6h and 18h lookbacks.
* Buy the dip: hold the up-to-3 weakest symbols whose z-score is negative,
  weighted by dip depth (0.5 + |z|), each capped at 24.5% of equity so the
  25% max-weight cap is never breached by the fill itself. Everything not
  allocated stays in cash, which is what lets the bot beat a fully invested
  buy-and-hold baseline in falling or choppy markets.
* If fewer than 3 symbols are dipping (a broad rise), fill the empty slots
  with the strongest symbols at half size, so the bot still participates in
  an uptrend and always makes enough trades for the guardrails.
* One bar after each rebalance, re-issue the same target: a sell's proceeds
  cannot fund a buy in the same reply, so the follow-up pass spends the cash
  the sells freed.
* Between rebalances the bot does nothing. Low turnover keeps the 10 bps fee
  plus 5 bps slippage plus pool impact from eating the edge.

No clock, no environment, no randomness: the same bars always produce the
same orders, byte for byte.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACKS = (6, 18)
SLOTS = 3
REBALANCE_EVERY = 24
FIRST_DECISION = 2  # relative bar index; needs 3 closes for a z-score
MAX_WEIGHT = 0.245  # just under the 2500 bps cap
FILL_FRACTION = 0.5  # half-size momentum fill when nothing is dipping
MIN_TRADE_MICRO = 10_000_000  # $10; skip dust rebalances
MAX_SLIPPAGE_BPS = 300

history = {}  # symbol -> [close, ...] in arrival order
pending_target = None  # target weights to re-issue on the follow-up bar


def zscore(closes):
    """Volatility-adjusted momentum, blended over the lookbacks."""
    n = len(closes)
    total = 0.0
    used = 0
    for lookback in LOOKBACKS:
        look = min(lookback, n - 1)
        if look < 2:
            continue
        momentum = math.log(closes[-1] / closes[-1 - look])
        returns = [math.log(closes[i] / closes[i - 1]) for i in range(n - look, n)]
        deviation = statistics.pstdev(returns) or 1e-9
        total += momentum / (deviation * math.sqrt(look))
        used += 1
    return total / used if used else 0.0


def compute_target(symbols):
    scores = {symbol: zscore(history[symbol]) for symbol in symbols}
    weakest_first = sorted(symbols, key=lambda s: (scores[s], s))
    dips = [s for s in weakest_first[:SLOTS] if scores[s] < 0.0]
    target = {symbol: 0.0 for symbol in symbols}
    if dips:
        weights = {s: 0.5 + abs(scores[s]) for s in dips}
        weight_sum = sum(weights.values())
        for symbol in dips:
            target[symbol] = min(MAX_WEIGHT, MAX_WEIGHT * SLOTS * weights[symbol] / weight_sum)
    empty_slots = SLOTS - len(dips)
    if empty_slots > 0:
        strongest_first = sorted(symbols, key=lambda s: (-scores[s], s))
        for symbol in strongest_first:
            if empty_slots <= 0:
                break
            if symbol not in dips:
                target[symbol] = MAX_WEIGHT * FILL_FRACTION
                empty_slots -= 1
    return target


def orders_for_target(state, target):
    equity = state.equity
    if equity <= 0:
        return []
    orders = []
    # Sells first in the list; the harness fills everything at the next open,
    # and sell proceeds cannot fund buys in the same reply, so buys below are
    # sized against the cash on hand right now.
    for symbol in sorted(target):
        held = state.positions.get(symbol)
        if held is None or held.qty <= 0:
            continue
        current_value = state.value(symbol, held.qty)
        wanted_value = int(target[symbol] * equity)
        excess = current_value - wanted_value
        if excess < MIN_TRADE_MICRO:
            continue
        if wanted_value <= 0:
            sell_qty = held.qty
        else:
            sell_qty = held.qty * excess // current_value
        if sell_qty > 0:
            orders.append(
                {"side": "sell", "symbol": symbol, "qty": sell_qty,
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}
            )
    cash_budget = int(state.cash * 0.995)
    for symbol in sorted(target, key=lambda s: (-target[s], s)):
        if target[symbol] <= 0:
            continue
        held = state.positions.get(symbol)
        current_value = state.value(symbol, held.qty) if held else 0
        deficit = int(target[symbol] * equity) - current_value
        spend = min(deficit, cash_budget, state.weight_room(symbol))
        if spend < MIN_TRADE_MICRO:
            continue
        orders.append(
            {"side": "buy", "symbol": symbol, "notional_quote_units": spend,
             "max_slippage_bps": MAX_SLIPPAGE_BPS}
        )
        cash_budget -= spend
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


def on_batch(state, batch):
    global pending_target
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    relative = state.seq - state.warmup_bars
    symbols = [s for s in sorted(state.symbols) if len(history.get(s, [])) >= 3]
    if len(symbols) < SLOTS:
        return []
    if relative >= FIRST_DECISION and (relative - FIRST_DECISION) % REBALANCE_EVERY == 0:
        pending_target = compute_target(symbols)
        return orders_for_target(state, pending_target)
    if (
        pending_target is not None
        and relative >= FIRST_DECISION + 1
        and (relative - FIRST_DECISION - 1) % REBALANCE_EVERY == 0
    ):
        target = pending_target
        pending_target = None
        return orders_for_target(state, target)
    return []


if __name__ == "__main__":
    makefun_bars.run(on_batch)

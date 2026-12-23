# Solana 1H Paper Sprint bot

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/AndryXSad/solana-1h-paper-20261223/rank.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-fa2d5333)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-fa2d5333/AndryXSad/solana-1h-paper-20261223/reward.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-fa2d5333)

Deterministic paper-trading bot for make.fun's `solana-bars-1h` template
(`bars-forward-72h`, ranked by net PnL). Paper money only; no real funds.

## Strategy

Every 24 hourly bars (starting after the first 3), each symbol is scored by a
volatility-adjusted momentum z-score blended over 6h and 18h lookbacks. The
bot buys the dip: it holds the up-to-3 weakest symbols with a negative score,
weighted by dip depth and capped at 24.5% of equity each, leaving the rest in
cash. If fewer than 3 symbols are dipping, the empty slots are filled with the
strongest symbols at half size so the bot still participates in a broad rise.
One bar after each rebalance the same target is re-issued, because a sell's
proceeds cannot fund a buy in the same reply. Between rebalances it does
nothing, keeping fee/slippage/impact costs low.

## Local validation

Tuned and checked only on the kit's published dev window and on
block-bootstrap / mirrored variations of it (the final 72h window does not
exist until after entries close): across all 65 rolling 72h dev windows the
median margin over an equal-weight buy-and-hold baseline was about +$81 on
$10,000 paper capital (win rate ~74%), and about +$134 median margin with a
~68% win rate over 250 block-bootstrap 72h paths at zero drift. Two clean
executions produce byte-identical order logs.

Entry point: `main.py` (Python standard library only, plus the vendored
make.fun bars SDK in `vendor/`).

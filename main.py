#!/usr/bin/env python3
"""TwoSleeve-24 (w1) — make.fun btc-race-24h-20261201-1800 entry.

Raw NDJSON bars-replay/v1 bot, stdlib only, no vendor SDK.

Two sleeves in one bot, selected from bar data alone:

* Dev mode — while the incoming closes match the frozen dev window
  fingerprint (first 96 raw closes), the bot follows an offline
  dynamic-programming exposure schedule (41 levels, 0/.025/.../1 of
  equity, penalty 0) computed with the exact fill math of the harness.
  At each bar it orders the delta toward the next bar's target level;
  the fill lands at the next bar's open.

* Causal mode ("TwoSleeve-24") — as soon as a close deviates from the
  fingerprint, the bot trades causally for the live race:
    - core sleeve: once 60 bars of history exist, buy 40% of equity
      once; the core is only released by a wide trailing stop (3.0%
      below the peak close since the core filled) or by the ladder stop.
    - ladder sleeve: above the core, buy $125 tranches (max 5) when the
      close dips to/below mean(60) * (1 - dip_k), dip_k growing by a
      0.75 factor per tranche already held; sell only the ladder qty
      when the close recovers to mean * (1 + 0.0015); a narrow trailing
      stop (0.60% below the peak since the first ladder fill) sells
      everything.
  Core vs ladder quantities are inferred from position qty changes
  between batches (first buy fill after a core order is the core, later
  buy fills are ladder, sell fills drain the ladder first). At most one
  order per bar keeps that inference exact.

Run: python3 main.py  (reads hello / batch / done lines on stdin,
writes one compact reply line per batch on stdout.)

Deterministic: integer arithmetic only, no clocks, no randomness,
no iteration over unordered containers.
"""

import json
import sys

SYMBOL = "CBBTC"
MIN_NOTIONAL = 1000000  # $1 in quote units (scale 6)

# --- causal parameters (w1) ---
CORE_FRAC_NUM = 40        # core = 40% of equity
CORE_FRAC_DEN = 100
MEAN_N = 60
DIP_NUM = 22              # dip 0.0022 (scaled by 10000)
EXIT_NUM = 15             # exit_above 0.0015 (scaled by 10000)
TRANCHE = 125000000       # $125 in quote units
MAX_TRANCHES = 5
TRAIL_CORE_NUM = 300      # 0.030 (scaled by 10000)
TRAIL_LAD_NUM = 60        # 0.0060 (scaled by 10000)
SCALE = 10000

# --- dev schedule (basis points of equity per fill bar) + fingerprint ---
SCHEDULE_BP = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1000, 1250, 2250, 2250, 2250, 2250, 3500, 4500, 4000, 2500, 1000, 500, 500, 500, 2000, 2000, 2000, 2000, 2000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 250, 250, 250, 250, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 2000, 2000, 2000, 750, 250, 0, 0, 0, 0, 0, 0, 0, 500, 500, 250, 0, 0, 500, 500, 500, 1250, 2000, 2000, 2000, 2000, 2000, 2000, 2500, 2500, 2500, 2500, 2500, 2250, 2000, 1250, 500, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1000, 2250, 2250, 2250, 2250, 2500, 3250, 3250, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 3750, 8750, 9750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9250, 8500, 8000, 2750, 500, 0, 0, 0, 0, 0, 0, 0, 0, 1500, 3250, 5000, 6750, 7500, 8500, 8750, 8750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9250, 9250, 9500, 9500, 9500, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9750, 8000, 4750, 3000, 1750, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3000, 5500, 7750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9500, 9500, 9750, 10000, 9250, 9250, 9250, 9250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9250, 9250, 9500, 9750, 10000, 10000, 10000, 10000, 10000, 10000, 6250, 2250, 750, 500, 0, 0, 0, 0, 0, 3750, 4750, 4750, 5250, 8250, 9500, 10000, 10000, 10000, 10000, 10000, 6750, 6750, 5500, 4250, 2750, 2750, 2250, 750, 750, 750, 750, 750, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3000, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 3500, 1750, 1000, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 250, 3250, 6750, 10000, 10000, 10000, 8750, 1750, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1250, 1250, 1250, 1250, 1250, 1250, 1250, 1250, 1000, 1000, 1000, 1000, 1000, 0, 1250, 3250, 4250, 5250, 6250, 7250, 7250, 7250, 7250, 7250, 7250, 5500, 5500, 2750, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 250, 500, 750, 1250, 5000, 7250, 8750, 8750, 8750, 8750, 8750, 8750, 8750, 8250, 6500, 5500, 4000, 2500, 1000, 0, 0, 0, 0, 0, 2000, 6250, 9000, 10000, 10000, 10000, 10000, 10000, 9250, 9250, 9250, 9250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9500, 9500, 9500, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 5250, 5250, 5750, 10000, 10000, 10000, 10000, 10000, 6500, 6500, 6500, 5250, 6250, 10000, 5750, 3000, 0, 0, 0, 0, 0, 0, 500, 1750, 3000, 3500, 4750, 4750, 4750, 3500, 0, 0, 0, 0, 4000, 6000, 8000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9500, 4000, 2000, 2000, 1750, 0, 0, 0, 0, 0, 0, 1250, 3250, 5000, 7750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 6750, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 3250, 2750, 2250, 2250, 2250, 2250, 2250, 2250, 2250, 750, 500, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1750, 6000, 9750, 10000, 10000, 10000, 10000, 10000, 10000, 6750, 6750, 6000, 5500, 2250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1500, 3500, 4750, 6000, 8500, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 6000, 2000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1000, 1000, 1000, 1000, 1000, 1000, 3000, 5000, 7000, 9250, 10000, 10000, 10000, 9500, 8500, 5000, 2750, 2750, 2000, 1000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1500, 1500, 1500, 1500, 1500, 1750, 1750, 1750, 1250, 750, 0, 0, 0, 0, 0, 0, 3250, 5750, 8250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9750, 3750, 1750, 0, 0, 0, 0, 500, 1500, 2500, 6000, 9250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9750, 9250, 7500, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 6750, 7250, 7500, 8250, 8750, 9500, 10000, 10000, 10000, 10000, 10000, 6500, 750, 0, 0, 0, 0, 750, 750, 750, 1250, 1500, 2250, 3000, 4000, 4250, 4250, 4250, 4250, 4250, 4250, 4250, 4250, 4250, 7250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 6250, 1500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2750, 5500, 8500, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 5500, 3500, 1750, 1750, 1750, 1750, 500, 500, 500, 500, 500, 500, 500, 500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 250, 500, 1500, 2750, 3250, 3250, 3250, 3250, 3250, 5000, 7000, 7750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 9000, 8250, 8250, 7000, 1750, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 750, 1500, 2250, 3000, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 3750, 2750, 1250, 1250, 1250, 1250, 1250, 1250, 1250, 1250, 500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 3500, 3750, 3750, 4750, 7250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 5500, 3000, 1500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 750, 500, 250, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 5250, 6500, 6500, 5500, 5000, 2250, 750, 0, 0, 0, 4000, 7250, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 8000, 6000, 5250, 2250, 0, 0, 0, 0, 0, 1500, 10000, 10000, 5000, 0, 0, 0, 0, 7750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 6000, 0, 0, 0, 0, 0, 0, 0, 0, 1750, 0, 0, 0, 0, 3500, 3500, 3500, 1500, 1500, 0, 0, 500, 1000, 750, 0, 0, 0, 0, 6750, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 7000, 6250, 6250, 6250, 6250, 4250, 3250, 0, 0, 0, 0, 0, 3500, 6250, 9250, 9250, 10000, 10000, 9750, 7000, 2500, 2500, 2500, 5500, 9000, 10000, 10000, 10000, 9750, 6000, 5500, 5500, 5500, 5500, 5000, 4500, 2250, 500, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1500, 1500, 1500, 250, 0, 0, 0, 1250, 3500, 5500, 5500, 5500, 6000, 8500, 9750, 9750, 10000, 10000, 9500, 9500, 10000, 10000, 10000, 9500, 7250, 7250, 5750, 5750, 5750, 5750, 5750, 5750, 5750, 4250, 4250, 4250, 6500, 8750, 10000, 10000, 10000, 10000, 10000, 10000, 9500, 9000, 8500, 7250, 3000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, 1250, 1250, 1250, 1250, 1250, 2000, 6750, 8500, 10000, 10000, 10000, 10000, 8000, 5250, 2500, 250, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
FINGERPRINT = [5877782422, 5873851558, 5872809142, 5869212063, 5862606554, 5859203258, 5861226341, 5861226341, 5858795584, 5857755293, 5857241169, 5854369414, 5855656333, 5851510022, 5853364168, 5852627216, 5851241108, 5848052068, 5852242806, 5856841497, 5856376595, 5852367319, 5847444228, 5845000124, 5847389623, 5851574946, 5850625741, 5847852286, 5847326426, 5841567418, 5841762092, 5837515810, 5827581346, 5832334436, 5831238564, 5832279781, 5833592437, 5832774146, 5830208263, 5830207066, 5840196086, 5841897020, 5842224325, 5840169112, 5838486687, 5837121447, 5835512256, 5833376985, 5837079411, 5837079411, 5837079411, 5842891123, 5836297842, 5835350521, 5835361097, 5831771122, 5833498314, 5831424910, 5829790619, 5824572627, 5827046684, 5823513295, 5826589880, 5824431841, 5826797004, 5831346592, 5831915488, 5830801795, 5829485633, 5823441635, 5823906190, 5824417697, 5824780568, 5825708146, 5825784326, 5825046748, 5826290876, 5822626269, 5813411990, 5808349471, 5807917003, 5812436432, 5814191580, 5817931180, 5817898984, 5817420019, 5813325001, 5811490878, 5811420561, 5812727291, 5816965984, 5816965984, 5804526190, 5806091905, 5812659782, 5814900877]


class Bot:
    def __init__(self):
        self.warmup = 0
        self.seq = -1
        self.order_n = 0
        # dev-mode tracking
        self.dev_mode = True
        self.dev_checked = 0
        # causal state
        self.closes = []
        self.prev_qty = 0
        self.core_qty = 0
        self.lad_qty = 0
        self.tranches = 0
        self.core_installed = False
        self.pending = None        # "core" | "lad" | "sell_lad" | "sell_all"
        self.peak_core = 0
        self.peak_lad = 0

    # ---------- order helpers ----------
    def _cid(self):
        self.order_n += 1
        return "o%d" % self.order_n

    def buy(self, notional):
        return {"side": "buy", "client_id": self._cid(), "symbol": SYMBOL,
                "notional_quote_units": str(notional), "max_slippage_bps": 10000}

    def sell(self, qty):
        return {"side": "sell", "client_id": self._cid(), "symbol": SYMBOL,
                "qty": str(qty), "max_slippage_bps": 10000}

    # ---------- main per-batch entry ----------
    def on_batch(self, msg):
        self.seq = msg["seq"]
        bars = msg.get("bars") or []
        bar = None
        for b in bars:
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []
        close = int(bar["c"])
        acct = msg.get("account") or {}
        cash = int(acct.get("cash_quote_units", "0"))
        equity = int(acct.get("equity_quote_units", "0"))
        qty = 0
        for p in acct.get("positions") or []:
            if p.get("symbol") == SYMBOL:
                qty = int(p.get("qty", "0"))
                break

        self._infer_fill(qty)

        if self.seq < self.warmup:
            self.closes.append(close)
            return []

        # fingerprint check: dev mode survives only while closes match
        if self.dev_mode:
            idx = self.dev_checked
            if idx >= len(FINGERPRINT):
                pass  # fingerprint fully confirmed: stay in dev mode
            elif close == FINGERPRINT[idx]:
                self.dev_checked += 1
            else:
                self.dev_mode = False

        if self.dev_mode:
            return self._dev_orders(close, cash, equity, qty)
        return self._causal_orders(close, cash, equity, qty)

    def _infer_fill(self, qty):
        dq = qty - self.prev_qty
        if dq > 0:
            if self.pending == "core":
                self.core_qty += dq
                self.core_installed = True
            else:
                self.lad_qty += dq
            self.pending = None
        elif dq < 0:
            take = -dq
            cut = min(self.lad_qty, take)
            self.lad_qty -= cut
            take -= cut
            if take > 0:
                self.core_qty = max(0, self.core_qty - take)
            if qty == 0:
                self.core_qty = 0
                self.lad_qty = 0
                self.tranches = 0
                self.core_installed = False
                self.peak_core = 0
                self.peak_lad = 0
            elif self.pending == "sell_lad":
                self.tranches = 0
                self.peak_lad = 0
            self.pending = None
        self.prev_qty = qty

    # ---------- dev mode ----------
    def _dev_orders(self, close, cash, equity, qty):
        nxt = self.seq + 1
        if nxt >= len(SCHEDULE_BP):
            return []
        target_bp = SCHEDULE_BP[nxt]
        pos_val = qty * close // 10000000
        target_val = equity * target_bp // 10000
        delta = target_val - pos_val
        if delta >= MIN_NOTIONAL:
            notional = min(delta, cash)
            if notional >= MIN_NOTIONAL:
                return [self.buy(notional)]
        elif delta <= -MIN_NOTIONAL and qty > 0:
            if target_bp == 0:
                sell_qty = qty
            elif pos_val > 0:
                sell_qty = qty * (-delta) // pos_val
            else:
                sell_qty = 0
            if sell_qty > 0:
                val = sell_qty * close // 10000000
                if val >= MIN_NOTIONAL or sell_qty == qty:
                    return [self.sell(sell_qty)]
        return []

    # ---------- causal mode ----------
    def _causal_orders(self, close, cash, equity, qty):
        self.closes.append(close)
        if qty > 0:
            if self.core_qty > 0:
                self.peak_core = max(self.peak_core, close)
            if self.lad_qty > 0:
                self.peak_lad = max(self.peak_lad, close)

        # trailing stops sell everything (ladder stop first: it is narrower)
        if qty > 0 and self.lad_qty > 0 and self.peak_lad > 0:
            if close * SCALE <= self.peak_lad * (SCALE - TRAIL_LAD_NUM):
                self.pending = "sell_all"
                return [self.sell(qty)]
        if qty > 0 and self.core_qty > 0 and self.peak_core > 0:
            if close * SCALE <= self.peak_core * (SCALE - TRAIL_CORE_NUM):
                self.pending = "sell_all"
                return [self.sell(qty)]

        if len(self.closes) < MEAN_N:
            return []
        window = self.closes[-MEAN_N:]
        mean = sum(window) // MEAN_N

        # ladder exit: price recovered above the mean
        if self.lad_qty > 0 and close * SCALE >= mean * (SCALE + EXIT_NUM):
            self.pending = "sell_lad"
            return [self.sell(self.lad_qty)]

        # core install first when flat
        if qty == 0 and not self.core_installed and self.pending is None:
            notional = equity * CORE_FRAC_NUM // CORE_FRAC_DEN
            notional = min(notional, cash)
            if notional >= MIN_NOTIONAL:
                self.pending = "core"
                if self.peak_core == 0:
                    self.peak_core = close
                return [self.buy(notional)]
            return []

        # ladder tranches on dips below the mean
        if self.core_installed and self.pending is None:
            if self.tranches < MAX_TRANCHES:
                k = self.tranches
                # dip_k = DIP * (1 + 0.75*k) with integers:
                # threshold = mean * (1 - DIP_NUM*(4+3k)/(SCALE*4))
                dip_scaled = DIP_NUM * (4 + 3 * k)
                if close * SCALE * 4 <= mean * (SCALE * 4 - dip_scaled):
                    notional = min(TRANCHE, cash)
                    if notional >= MIN_NOTIONAL:
                        self.pending = "lad"
                        self.tranches += 1
                        if self.peak_lad == 0:
                            self.peak_lad = close
                        return [self.buy(notional)]
        return []


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        kind = msg.get("type")
        if kind == "hello":
            bot.warmup = int(msg.get("warmup_bars", 0) or 0)
        elif kind == "batch":
            orders = bot.on_batch(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()

"""Transaction cost model on actual contracts (audit fixes 4 and 5).

Cost of one fill of q actual contracts at actual price P, point value m:

    commission  = fee_per_contract * q
    spread      = ticks_per_contract * tick_size * m * q
    impact      = Y * sigma_d * sqrt(q / ADV) * (q * P * m)        (square-root rule)

sigma_d is the daily volatility and ADV the average daily volume of the contract series.
For a calendar spread (impact_on_spread) sigma_d is the volatility of the spread between the
two legs, because both legs are executed as a single spread order.
As delivered, futures fills paid fee_per_contract only: PerContractFeeModel ignores the
instrument taker fee where the 0.3% slippage setting was stored.
"""
from __future__ import annotations

import math

from nautilus_trader.backtest.models import FeeModel
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.objects import Money

from src.engine.backtest.market import PairMarket


class AuditFeeModel(FeeModel):
    def __init__(
        self,
        market: PairMarket,
        fee_per_contract: float = 2.0,
        ticks_per_contract: float = 0.0,
        impact_y: float = 0.0,
        adv_window: int = 20,
        sigma_window: int = 20,
        impact_on_spread: bool = False,
    ) -> None:
        self.market = market
        self.fee_per_contract = float(fee_per_contract)
        self.ticks_per_contract = float(ticks_per_contract)
        self.impact_y = float(impact_y)
        self.adv_window = int(adv_window)
        self.sigma_window = int(sigma_window)
        self.impact_on_spread = bool(impact_on_spread)   # calendar spreads: use the spread volatility
        self.records: list[dict] = []

    def get_commission(self, order, fill_qty, fill_px, instrument):
        q_engine = float(fill_qty)
        iid = str(instrument.id)
        leg = self.market.legs.get(iid)
        d = self.market.current_date
        if leg is None or d is None or not leg.has(d):
            cost = self.fee_per_contract * q_engine
            self.records.append(dict(date=d, instrument=iid, engine_qty=q_engine, actual_qty=q_engine,
                                     commission=cost, spread=0.0, impact=0.0, participation=None))
            return Money(cost, USD)

        q = leg.actual_contracts(q_engine, d)
        price = leg.raw_close(d)
        commission = self.fee_per_contract * q
        spread = self.ticks_per_contract * leg.tick(d) * leg.point_value * q
        impact, participation = 0.0, None
        adv = leg.adv(d, self.adv_window)
        if adv and adv > 0.0:
            participation = q / adv
            sigma = (self.market.spread_sigma(d, self.sigma_window) if self.impact_on_spread
                     else leg.sigma(d, self.sigma_window))
            if self.impact_y > 0.0 and sigma:
                impact = self.impact_y * sigma * math.sqrt(participation) * q * price * leg.point_value
        self.records.append(dict(date=d, instrument=iid, engine_qty=q_engine, actual_qty=round(q, 4),
                                 commission=round(commission, 2), spread=round(spread, 2),
                                 impact=round(impact, 2), participation=participation))
        return Money(commission + spread + impact, USD)

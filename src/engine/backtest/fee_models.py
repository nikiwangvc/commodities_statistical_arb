"""Optional fee models for the native futures backtest path (audit A07).

Only used when a caller opts in (``configure_venue_fee_model(...,
apply_futures_slippage=True)``).  The default futures path keeps
NautilusTrader's ``PerContractFeeModel``, which charges the per-contract fee
only and ignores the configured slippage.
"""
from __future__ import annotations

from nautilus_trader.backtest.models import FeeModel
from nautilus_trader.model.objects import Money


class PerContractPlusNotionalSlippageFeeModel(FeeModel):
    """Per-contract fee plus proportional slippage, charged as commission.

    commission = fee_per_contract * fill_qty
               + slippage_rate * fill_qty * fill_px * multiplier

    The slippage is booked as a cash cost on every fill (each leg, entry and
    exit) instead of moving the fill price.  In USD this equals a fill price
    worse by ``slippage_rate`` (proportional) in the adverse direction.
    """

    def __init__(self, fee_per_contract: Money, slippage_rate: float) -> None:
        super().__init__()
        self._fee = fee_per_contract
        self._rate = float(slippage_rate)

    def get_commission(self, order, fill_qty, fill_px, instrument) -> Money:
        qty = float(fill_qty)
        notional = qty * float(fill_px) * float(instrument.multiplier)
        amount = self._fee.as_double() * qty + self._rate * notional
        return Money(amount, self._fee.currency)

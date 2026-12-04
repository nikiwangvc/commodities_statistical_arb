"""Lazy factory for the real paper-only client."""

import logging
from time import monotonic
from zoneinfo import ZoneInfo

COMPETING_SESSION = "another IBKR session is using market data: log out of mobile/web during 15:55-17:00 ET"


class CompetingMarketDataSession(ValueError):
    code = 10197

    def __init__(self):
        super().__init__(COMPETING_SESSION)


def make_client():
    from ib_async import Contract, IB, Order

    # The CLI writes redacted broker responses to its own audit log.
    logging.getLogger("ib_async").setLevel(logging.CRITICAL + 1)

    class PaperIB(IB):
        RequestTimeout = 20
        RaiseRequestErrors = True
        contract_factory = staticmethod(Contract)
        order_factory = staticmethod(Order)

        def connect(self, host, port, *, clientId):
            # Check managed accounts before any high-level startup requests.
            # In particular IB.connect auto-binds manual orders on client 0.
            self.wrapper.clientId = clientId
            self.run(self.client.connectAsync(host, port, clientId, timeout=10))

        def bind_manual_order(self, perm_id):
            # ib_async keys both an unbound order and its negative-ID bound
            # version by permId, and does not update the cached orderId.
            trade = self.wrapper.trades.get(perm_id)
            if trade and not trade.order.orderId:
                self.wrapper.trades.pop(perm_id)
                if self.wrapper.permId2Trade.get(perm_id) is trade:
                    self.wrapper.permId2Trade.pop(perm_id)
            return self.reqOpenOrders()

        def accountSummary(self):
            # ib_async's default tag list omits the P&L tags.
            request_id = self.client.getReqId()
            future = self.wrapper.startReq(request_id)
            self.client.reqAccountSummary(request_id, "All", "NetLiquidation,UnrealizedPnL,RealizedPnL")
            try:
                self._run(future)
                values = list(self.wrapper.acctSummary.values())
            except Exception:
                # Some gateways reject the P&L tags. Retain the standard NAV
                # response if available and leave those tags unavailable.
                values = []
            finally:
                self.client.cancelAccountSummary(request_id)
            return values if any(row.tag == "NetLiquidation" for row in values) else super().accountSummary()

        def delayed_snapshot(self, contract, seconds):
            return self.fresh_quote(contract, seconds, 3, snapshot=True)

        def fresh_quote(self, contract, seconds, data_type, *, last_trade_day=None, snapshot=False):
            self.reqMarketDataType(data_type)
            self.wrapper.tickers.pop(hash(contract), None)
            ticker = self.reqMktData(contract, snapshot=True) if snapshot else self.reqMktData(contract)
            sides = {}
            unavailable = None
            request_id = self.wrapper.ticker2ReqId["mktData"][ticker]

            def record_error(req_id, code, message, _):
                nonlocal unavailable
                if req_id == request_id and code in {354, 10197} and unavailable != 10197:
                    unavailable = code

            def record_ticks(updated):
                for tick in updated.ticks:
                    if tick.tickType in {1, 66}:
                        sides["bid"] = tick.tickType
                    if tick.tickType in {2, 67}:
                        sides["ask"] = tick.tickType

            ticker.updateEvent += record_ticks
            self.errorEvent += record_error
            expected = {"bid": 1, "ask": 2} if data_type == 1 else {"bid": 66, "ask": 67}
            accepted_types = {1} if data_type == 1 else {3, 4}
            try:
                deadline = monotonic() + seconds
                while monotonic() < deadline:
                    self.sleep(min(0.2, max(0, deadline - monotonic())))
                    if unavailable == 10197:
                        raise CompetingMarketDataSession()
                    if unavailable == 354:
                        raise TimeoutError("IBKR error 354: market data is not subscribed")
                    if last_trade_day is not None:
                        stamp = ticker.delayedLastTimestamp
                        if (ticker.marketDataType in {3, 4} and 0 < ticker.last < 1e20
                                and stamp and stamp.tzinfo
                                and stamp.astimezone(ZoneInfo("America/New_York")).date() == last_trade_day):
                            return ticker
                        continue
                    # A snapshot owns a fresh ticker and may return a static
                    # book without delivering separate bid/ask update events.
                    if (ticker.marketDataType in accepted_types and (snapshot or sides == expected)
                            and 0 < ticker.bid <= ticker.ask < 1e20):
                        return ticker
                if last_trade_day is not None:
                    raise TimeoutError("No same-day delayed last trade within the market-data timeout")
                kind = "delayed snapshot" if snapshot else "quote"
                raise TimeoutError(f"No two-sided {kind} within the market-data timeout "
                                   f"(IBKR data type {ticker.marketDataType}, side ticks {sides})")
            finally:
                self.errorEvent -= record_error
                ticker.updateEvent -= record_ticks
                self.cancelMktData(contract)

    return PaperIB()

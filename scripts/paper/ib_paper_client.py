"""Lazy factory for the real paper-only client."""

import logging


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

    return PaperIB()

"""Calculate ledger P&L from archived fills and broker position values."""

from collections import Counter, defaultdict, deque
from decimal import Decimal

if __package__:
    from . import ibkr_mapping as mapping
else:
    import ibkr_mapping as mapping

PNL_TOLERANCE_USD = Decimal("1.00")  # broker vs ledger unrealized P&L tolerance (Pu, 2026-12-01)


def number(value):
    try:
        return mapping.decimal(value)
    except (ValueError, ArithmeticError):
        return None


def money(value):
    return "unavailable" if value is None else f"{value:.2f} USD"


def inventory(run, batches, read):
    known, fills = {}, {}
    for batch in batches:
        for leg in batch["legs"]:
            for order in leg["orders"]:
                ref = order["ref"]
                known[ref] = leg["ticket"], order
                for fill in order.get("fills", ()):
                    fills[fill["ExecID"]] = ref, fill
    for day in sorted(run.parent.iterdir()):
        if day.name > run.name:
            continue
        for fill in read(day / "ibkr/ib_api_executions.csv"):
            ref, exec_id = fill["OrderRef"], fill["ExecID"]
            if ref in known and exec_id and fill["DateTime"][:10] <= run.name:
                if exec_id not in fills or number(fill["Commission"]) is not None:
                    fills[exec_id] = ref, fill
    quantities, lots, multipliers = Counter(), defaultdict(deque), {}
    realized = commissions = Decimal(0)
    fees_known = True
    try:
        for ref, fill in sorted(fills.values(), key=lambda item: (item[1]["DateTime"], item[1]["ExecID"])):
            ticket, order = known[ref]
            symbol = ticket["local_symbol"]
            qty = mapping.decimal(fill["Quantity"])
            side = mapping.signed_side(fill["Side"])
            if (fill["LocalSymbol"] != symbol or side != order["side"]
                    or qty <= 0 or qty != int(qty) or fill["Currency"] != "USD"):
                raise ValueError("Fill disagrees with ledger order")
            normalized = mapping.normalize_price(
                symbol, mapping.decimal(fill["TradePrice"]), mapping.decimal(fill["Multiplier"]),
                mapping.decimal(ticket["ref_price"]), fill["PriceMagnifier"])
            px, point = normalized["price"], normalized["multiplier"]
            multipliers[symbol] = point
            quantities[ref] += qty
            qty *= 1 if side == "BUY" else -1
            queue = lots[symbol]
            fee = number(fill["Commission"]) if fill["CommissionCurrency"] == "USD" else None
            fee_per_lot = fee / abs(qty) if fee is not None else None
            while qty and queue and qty * queue[0][0] < 0:
                held, basis, open_fee_per_lot = queue.popleft()
                closed = min(abs(held), abs(qty)) * (1 if held > 0 else -1)
                realized += closed * (px - basis) * point
                qty += closed
                if held != closed:
                    queue.appendleft((held - closed, basis, open_fee_per_lot))
            if qty:
                queue.append((qty, px, fee_per_lot))
            if fee is None:
                fees_known = False
            else:
                commissions += fee
        if any(order["filled"] != quantities[ref] for ref, (_, order) in known.items()):
            raise ValueError("Execution history disagrees with the ledger")
    except (ValueError, ArithmeticError):
        return None, None, None, {}
    return lots, realized, commissions if fees_known else None, multipliers


def describe(run, batches, read, nav):
    out = run / "ibkr"
    pnl = read(out / "ib_api_pnl.csv")
    by_symbol = {row["LocalSymbol"]: row for row in pnl if row["Scope"] == "position"}
    positions = {row["LocalSymbol"] for row in read(out / "flex_positions_raw.csv") if number(row["Qty"])}
    account = next((row for row in pnl if row["Scope"] == "account"), {})
    lines = ["", "## P&L", "",
             "NAV differences between snapshots are not P&L. Starting NAV of 1,000,000 is assumed unless verified.",
             ""]
    for name, row in [("Account", account),
                      *((symbol, by_symbol.get(symbol, {})) for symbol in sorted(positions | by_symbol.keys()))]:
        value = f" · position value {row.get('value', 'unavailable')}" if name != "Account" else ""
        lines.append(f"- IBKR {name} · daily {row.get('dailyPnL', 'unavailable')} · "
                     f"unrealized {row.get('unrealizedPnL', 'unavailable')} · "
                     f"realized {row.get('realizedPnL', 'unavailable')}{value} · "
                     f"API receipt {row.get('Timestamp', 'unavailable')}")
    for tag in read(out / "account_summary.csv"):
        if tag["Tag"] != "NetLiquidation":
            lines.append(f"- IBKR account summary {tag['Tag']} {tag['Value']} {tag['Currency']} · "
                         f"API receipt {tag['Timestamp']}")
    lots, realized, commissions, multipliers = inventory(run, batches, read)
    residuals = []
    usd = nav and nav[0]["Currency"] == "USD"

    def reconcile(name, broker, ledger):
        if broker is not None and ledger is not None and abs(broker - ledger) > PNL_TOLERANCE_USD:
            residuals.append(f"- Unrealized P&L reconciliation item for {name} · IBKR minus ledger "
                             f"{money(broker - ledger)}. Check mark timing, settlement versus last, and cost basis.")

    total = Decimal(0) if lots is not None and (out / "flex_positions_raw.csv").is_file() else None
    gross_total = total
    for symbol in sorted(positions | by_symbol.keys() | (lots or {}).keys()):
        queue = (lots or {}).get(symbol, ())
        if not queue and symbol not in positions and symbol not in by_symbol:
            continue
        qty = sum(q for q, _, _ in queue)
        basis = sum(q * px for q, px, _ in queue) / qty if qty else None
        open_fees = sum(abs(q) * fee for q, _, fee in queue) if all(
            fee is not None for _, _, fee in queue) else None
        row = by_symbol.get(symbol, {})
        value = number(row.get("value"))
        point = multipliers.get(symbol)
        mark = None
        if (usd and point and qty and value is not None and number(row.get("position")) == qty
                and row.get("Timestamp") not in (None, "", "unavailable")):
            candidate = value / (qty * point)
            if candidate > 0:
                mark = candidate
        gross = (mark - basis) * qty * point if mark is not None else None
        unrealized = gross - open_fees if gross is not None and open_fees is not None else None
        if total is not None:
            total = total + unrealized if unrealized is not None else None
        if gross_total is not None:
            gross_total = gross_total + gross if gross is not None else None
        lines.append(f"- Ledger {symbol} · average open fill cost {basis if basis is not None else 'unavailable'} · "
                     f"unrealized {money(unrealized)} (after open commissions) · "
                     f"mark {mark if mark is not None else 'unavailable'} "
                     f"(IBKR reqPnLSingle position value / signed lots / point value, "
                     f"API receipt {row.get('Timestamp', 'unavailable')})")
        if usd:
            reconcile(symbol, number(row.get("unrealizedPnL")), unrealized)
    if usd:
        reconcile("account", number(account.get("unrealizedPnL")), total)
    net = realized + gross_total - commissions if None not in (realized, gross_total, commissions) else None
    lines.append(f"- Ledger to date · FIFO realized before commissions {money(realized)} · "
                 f"unrealized {money(total)} · commissions {money(commissions)} · net P&L {money(net)}")
    return lines, residuals

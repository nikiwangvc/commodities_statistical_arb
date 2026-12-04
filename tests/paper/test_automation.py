"""Exercise Amendment 2 against a fake IB client and temporary run directories."""

from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
import csv
import gzip
import json
from math import log
import shutil
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

from scripts.paper import daily_signal, databento_key_store, ib_paper_trader as trader
from scripts.paper import ib_paper_client
from scripts.paper import paper_auto_execution as auto, paper_auto_report
from test_ib_paper_trader import FakeIB


@pytest.fixture
def amendment_evidence(tmp_path):
    source = Path("C:/Users/25408/orca/commodities_statistical_arb/data/paper/runs")
    runs = tmp_path / "data/paper/runs"
    for day, book in (("2026-11-25", "ibkr"), ("2026-11-25", "diag_d1"),
                      ("2026-11-30", "diag_d1/ibkr")):
        if not (source / day / book).is_dir():
            pytest.skip("Local Amendment 1 exports required")
        shutil.copytree(source / day / book, runs / day / book)
    return runs


def test_seed_rejects_disagreement_and_existing_ledger(amendment_evidence):
    runs = amendment_evidence
    positions = runs / "2026-11-30/diag_d1/ibkr/flex_positions_raw.csv"
    original = positions.read_bytes()
    positions.write_bytes(original.replace(b"CSCF7,-2.0", b"CSCF7,-1.0"))
    with pytest.raises(ValueError, match="disagree with the closing IBKR positions"):
        paper_auto_report.seed_ledger(runs)
    positions.write_bytes(original)
    ledger = paper_auto_report.seed_ledger(runs)
    seeded = ledger.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        paper_auto_report.seed_ledger(runs)
    assert ledger.read_bytes() == seeded


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell daily runner")
def test_seeded_d1_snapshots_and_run_daily(amendment_evidence, scenario):
    runs = amendment_evidence
    archive = Path("C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/"
                   "eligible_dated_contract_bars_through_20261124_20261128_CB_CSC.csv.gz")
    if not archive.exists():
        pytest.skip("Local November 2026 bars required")
    ledger = paper_auto_report.seed_ledger(runs)
    batches = json.loads(ledger.read_text())
    assert batches[0]["done"]
    cb, csc = [leg["orders"][0] for leg in batches[0]["legs"]]
    assert [(fill["TradePrice"], fill["Commission"]) for fill in cb["fills"] + csc["fills"]] == [
        ("135.975", "2.96"), ("1.583", "2.96"), ("1.582", "2.96")]
    scenario.runs = runs
    broker = scenario.broker
    broker.expire()
    broker.positions = [NS(contract=broker.contract_factory(localSymbol=symbol, exchange="CME", currency="USD"),
                           position=qty, avgCost=0) for symbol, qty in (("CBF7", 1), ("CSCF7", -2))]
    broker.completed = [broker.trade(broker.positions[0].contract,
                                     NS(orderRef=cb["ref"], permId=697772767, action="BUY",
                                        orderType="LMT", tif="GTC", totalQuantity=0), status="Filled")]
    assert scenario.command("export") == 0
    paper_auto_report.snapshots(scenario.run, batches)
    assert [(row["local_symbol"], row["qty"]) for row in paper_auto_report.rows(
        scenario.run / "diag_d1/positions_input.csv")] == [("CBF7", "1"), ("CSCF7", "-2")]
    root = runs.parents[2]
    scripts = root / "scripts/paper"
    scripts.mkdir(parents=True)
    shutil.copytree("src/config/paper", root / "src/config/paper")
    shutil.copyfile("scripts/paper/run_daily.ps1", scripts / "run_daily.ps1")
    (scripts / "ingest_topup.py").write_text(f"print({str(archive)!r})\n")
    signal_script = Path("scripts/paper/daily_signal.py").resolve()
    (scripts / "daily_signal.py").write_text(f"import runpy\nrunpy.run_path({str(signal_script)!r}, run_name='__main__')\n")
    result = subprocess.run([databento_key_store.POWERSHELL, "-NoProfile", "-NonInteractive",
                             "-ExecutionPolicy", "Bypass", "-File", str(scripts / "run_daily.ps1"),
                             "-RunDate", scenario.run.name], capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, (result.stdout, result.stderr)
    signal, = paper_auto_report.rows(scenario.run / "diag_d1/signal_log.csv")
    assert (signal["current_qty_a"], signal["current_qty_b"]) == ("1", "-2")
    assert signal["action"] == "hold"
    assert signal["block_reason"] != "positions_mismatch"

    # Supply fake subsequent dairy closes at the last observed prices so
    # the unmodified shadow holding-period rule can mature.
    with gzip.open(archive, "rt", encoding="utf-8-sig", newline="") as stream:
        latest = [row for row in csv.DictReader(stream)
                  if row["bar_interval_start_utc"].startswith("2026-11-25")]
    assert {row["product_root"] for row in latest} >= {"CB", "CSC"}
    new_bars = root / "fake_closes.csv"
    with new_bars.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=daily_signal.BAR_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for day in (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)):
            available = f"{day + timedelta(days=1)}T00:00:00Z"
            for row in latest:
                writer.writerow(dict(row, bar_interval_start_utc=f"{day}T00:00:00Z",
                                     bar_interval_end_utc=available, metadata_known_at=available))
    for day in ("2026-12-02", "2026-12-03"):
        run = runs / day
        run.mkdir()
        paper_auto_report.snapshots(run, batches)
        book = run / "diag_d1"
        daily_signal.main(["--dated-bars", str(archive), "--new-bars", str(new_bars),
                           "--config", "src/config/paper/diag_d1.json", "--pair", "CBCSC",
                           "--as-of", day, "--since", "2026-11-30", "--since-bar", "2026-11-25",
                           "--positions", str(book / "positions_input.csv"), "--out-dir", str(book)])
        catchup = paper_auto_report.rows(book / "catchup_signal_log.csv")
        assert any(row["bar_date"] == "2026-11-30" for row in catchup)
        tickets = paper_auto_report.rows(book / "order_ticket.csv")
        if tickets:
            break
    assert {(row["local_symbol"], row["side"], row["qty"], row["reason"]) for row in tickets} == {
        ("CBF7", "SELL", "1", "time_exit"), ("CSCF7", "BUY", "2", "time_exit")}
    previous = book / "signal_log.csv"
    carried_run = runs / (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    carried_run.mkdir()
    paper_auto_report.snapshots(carried_run, batches)
    carried_book = carried_run / "diag_d1"
    daily_signal.main(["--dated-bars", str(archive), "--new-bars", str(new_bars),
                       "--config", "src/config/paper/diag_d1.json", "--pair", "CBCSC",
                       "--as-of", carried_run.name, "--since", day,
                       "--previous-book-signal", str(previous),
                       "--positions", str(carried_book / "positions_input.csv"), "--out-dir", str(carried_book)])
    regenerated = paper_auto_report.rows(carried_book / "order_ticket.csv")
    assert [(row["local_symbol"], row["qty"], row["reason"], row["signal_bar_date"]) for row in regenerated] == [
        (row["local_symbol"], row["qty"], row["reason"], row["signal_bar_date"]) for row in tickets]
    assert len(regenerated) == 2 and all(row["run_date"] == carried_run.name for row in regenerated)


class Broker(FakeIB):
    def __init__(self, clock):
        super().__init__()
        self.clock = clock
        self.data_requests = []
        self.available_data = {1}
        self.closed = False

    def reqContractDetails(self, contract):
        details, = super().reqContractDetails(contract)
        day = self.clock().strftime("%Y%m%d")
        details.timeZoneId = "US/Central"
        details.liquidHours = f"{day}:CLOSED" if self.closed else f"{day}:0830-{day}:1330"
        details.tradingHours = f"{day}:0000-{day}:1600"
        return [details]

    def fresh_quote(self, contract, seconds, data_type):
        self.data_requests.append((contract.localSymbol, seconds, data_type))
        if data_type not in self.available_data:
            raise TimeoutError("fake market-data deadline")
        quote, = super().reqTickers(contract)
        quote.marketDataType = data_type
        return quote

    def expire(self, fills=None):
        fills = fills or {}
        positions = Counter({row.contract.localSymbol: row.position for row in self.positions})
        for trade in self.orders:
            filled = fills.get(trade.contract.localSymbol, 0)
            trade.orderStatus.filled = filled
            trade.orderStatus.status = "Filled" if filled == trade.order.totalQuantity else "Cancelled"
            trade.orderStatus.remaining = trade.order.totalQuantity - filled
            positions[trade.contract.localSymbol] += trader.signed(trade.order.action, filled)
            self.completed.append(trade)
        self.orders.clear()
        self.positions = [NS(contract=self.contract_factory(localSymbol=symbol, exchange="CME", currency="USD"),
                             position=qty, avgCost=0) for symbol, qty in positions.items() if qty]


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    class Scenario:
        now = datetime(2026, 12, 1, 14, 10, tzinfo=auto.ET)
        config = dict(client_id=77, start_date="2026-12-01", allow_delayed_quotes=True,
                      quote_timeout_seconds=3, session_wait_seconds=30)
        runs = tmp_path / "runs"
        stop = tmp_path / "STOP"
        broker = Broker(lambda: auto.now_et())

        @property
        def run(self):
            return self.runs / self.now.date().isoformat()

        def next_day(self):
            self.now += timedelta(days=1)
            self.run.mkdir(parents=True)

        def tickets(self, *, book="main", **changes):
            folder = self.run / book
            folder.mkdir(parents=True, exist_ok=True)
            day = self.run.name
            base = dict(run_date=day, pair="CBCSC", version=book, exchange="CME",
                        currency="USD", order_type="MKT", reason="entry",
                        signal_bar_date=(self.now.date() - timedelta(days=1)).isoformat())
            tickets = [
                dict(base, ticket_id=f"P-{day}-A", leg="a", local_symbol="CBF7",
                     multiplier=200, side="BUY", qty=1, ref_price=135),
                dict(base, ticket_id=f"P-{day}-B", leg="b", local_symbol="CSCF7",
                     multiplier=20000, side="SELL", qty=2, ref_price=1.558),
            ]
            tickets[0].update(changes)
            self.write_book(folder, tickets)
            return folder / "order_ticket.csv"

        def write_book(self, folder, tickets, current=(0, 0), target=(1, -2), action="enter_long"):
            day = self.run.name
            trader.mapping.write_csv(folder / "order_ticket.csv", trader.TICKETS, tickets)
            signal = dict(run_date=day, pair="CBCSC", version=folder.name, action=action,
                          contract_a="CBF7", contract_b="CSCF7", current_qty_a=current[0],
                          current_qty_b=current[1], target_qty_a=target[0], target_qty_b=target[1])
            trader.mapping.write_csv(folder / "signal_log.csv", signal, [signal])
            trader.mapping.write_csv(folder / "positions_input.csv", trader.mapping.POSITIONS,
                                     [dict(as_of=day, local_symbol=symbol, qty=qty, avg_cost="")
                                      for qty, symbol in zip(current, ("CBF7", "CSCF7")) if qty])

        def command(self, *args):
            def confirm(_):
                pytest.fail("Auto must never prompt")
            return trader.main([args[0], "--auto", *args[1:]],
                               client_factory=lambda: self.broker, input_fn=confirm)

        def audit(self):
            return [json.loads(line) for line in (self.run / "ibkr_paper.jsonl").read_text().splitlines()]

    scenario = Scenario()
    monkeypatch.setattr(auto, "now_et", lambda: scenario.now)
    monkeypatch.setattr(auto, "settings", lambda: (scenario.config, scenario.runs, scenario.stop))
    return scenario


@pytest.mark.parametrize(("options", "failure"), [
    (["--port", "7496"], "Only paper ports"),
    (["--port", "4001"], "Only paper ports"),
    (["--client-id", "0"], "configured client ID"),
    (["--host", "192.0.2.1"], "local paper broker"),
    (["--run-dir", "2026-11-30"], "today's run directory"),
])
def test_refuses_setup_before_connect(scenario, options, failure):
    assert scenario.command("export", *options) == 2
    assert not scenario.broker.connected
    assert failure in scenario.audit()[-1]["message"]


@pytest.mark.parametrize("accounts", [[], ["U9999999"], ["DU9999999", "DU9999998"]])
def test_refuses_wrong_account(scenario, accounts):
    scenario.broker.accounts = accounts
    assert scenario.command("export") == 2
    assert scenario.broker.disconnected
    assert not scenario.broker.submitted


def test_stop_guard(scenario):
    scenario.stop.touch()
    assert scenario.command("export") == 2
    assert not scenario.broker.connected
    assert "STOP" in scenario.audit()[-1]["message"]


def test_refuses_before_amendment_start(scenario):
    scenario.now -= timedelta(days=1)
    assert scenario.command("export") == 2
    assert not scenario.broker.connected
    assert "start date" in scenario.audit()[-1]["message"]


@pytest.mark.parametrize(("book", "changes", "failure"), [
    ("main", {"run_date": "2026-11-30"}, "today's tickets"),
    ("main", {"signal_bar_date": "2026-11-25"}, "stale entry"),
    ("main", {"qty": 10}, "lot limits"),
    ("main", {"version": "shadow"}, "tradable"),
    ("shadow", {}, "canonical"),
])
def test_ticket_guards(scenario, book, changes, failure):
    path = scenario.tickets(book=book, **changes)
    assert scenario.command("place", "--tickets", str(path)) == 2
    assert failure in scenario.audit()[-1]["message"]
    assert not scenario.broker.submitted


def test_position_mismatch(scenario):
    scenario.broker.positions = [NS(contract=NS(localSymbol="CBF7"), position=1)]
    assert scenario.command("export") == 2
    assert any(row["event"] == "position_residual" for row in scenario.audit())


@pytest.mark.parametrize(("hour", "minute", "closed", "code"), [
    (13, 49, False, 2), (13, 50, False, 0), (14, 25, False, 0),
    (14, 26, False, 2), (14, 10, True, 2),
])
def test_regular_session_boundaries(scenario, hour, minute, closed, code):
    scenario.now = scenario.now.replace(hour=hour, minute=minute)
    scenario.broker.closed = closed
    assert scenario.command("place", "--tickets", str(scenario.tickets())) == code
    assert len(scenario.broker.submitted) == (2 if code == 0 else 0)


@pytest.mark.parametrize("market_types", [{3}, set()])
def test_quote_timeout_falls_back_then_refuses_placement(scenario, market_types):
    scenario.config["allow_delayed_quotes"] = False
    scenario.broker.available_data = market_types
    assert scenario.command("place", "--tickets", str(scenario.tickets())) == 2
    assert scenario.broker.data_requests == [("CBF7", 3, 1), ("CBF7", 3, 3)]
    assert not scenario.broker.submitted
    if market_types:
        assert any(row["event"] == "quote_type" and row["data_type"] == 3 for row in scenario.audit())


@pytest.mark.parametrize("fallback", ["last", "reference", "unpriceable"])
def test_amendment3_prices_the_whole_spread_before_submitting(scenario, fallback):
    scenario.now = scenario.now.replace(day=3, minute=17)
    broker = scenario.broker
    broker.tick = 0.00025
    started = scenario.now
    sleeps = []
    requests = []

    def sleep(seconds):
        sleeps.append(seconds)
        scenario.now += timedelta(seconds=seconds)

    def quote(contract, seconds, data_type, *, last_trade_day=None):
        requests.append((scenario.now, contract.localSymbol, data_type, last_trade_day))
        if last_trade_day and fallback == "last":
            last = 135.061 if contract.localSymbol == "CBF7" else 1.5618
            return NS(marketDataType=3, last=last, delayedLastTimestamp=scenario.now - timedelta(minutes=15))
        if last_trade_day and fallback == "reference":
            return NS(marketDataType=3, last=500, delayedLastTimestamp=scenario.now - timedelta(days=1))
        raise TimeoutError("No two-sided quote")

    broker.sleep, broker.fresh_quote = sleep, quote
    path = scenario.tickets()
    tickets = trader.read_csv(path, trader.TICKETS)
    tickets[0]["ref_price"] = "135.013"
    if fallback == "unpriceable":
        tickets[0]["side"], tickets[1]["side"] = "SELL", "BUY"
        tickets[1]["ref_price"] = "0.00001"  # Valid positive input, below half a tick.
        scenario.write_book(path.parent, tickets, target=(-1, 2))
    else:
        scenario.write_book(path.parent, tickets)
    code = scenario.command("place", "--tickets", str(path))
    assert sleeps == [60, 60, 60]
    assert {request[0] for request in requests if request[3] is None} == {
        started + timedelta(minutes=i) for i in range(3)}
    if fallback == "unpriceable":
        assert code == 2
        assert not broker.submitted
        return
    assert code == 0
    assert [order.order.lmtPrice for order in broker.submitted] == (
        [135.05, 1.562] if fallback == "last" else [135.0, 1.558])
    audit = [row for row in scenario.audit() if row["event"] == "quote fallback"]
    assert [row["source"] for row in audit] == [
        "delayed last trade" if fallback == "last" else "ticket reference close"] * 2
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert len(broker.submitted) == 2


def test_displayed_cb_tick_and_csc_reference_are_both_priced(scenario):
    scenario.now = scenario.now.replace(day=4, minute=19)
    broker = scenario.broker
    broker.tick = 0.00025
    broker.sleep = lambda seconds: setattr(scenario, "now", scenario.now + timedelta(seconds=seconds))

    def quote(contract, seconds, data_type, *, last_trade_day=None):
        if contract.localSymbol == "CBF7" and last_trade_day is None:
            return NS(bid=132.75, ask=136.225, last=135, marketDataType=data_type)
        raise TimeoutError("No same-day last or two-sided quote")

    broker.fresh_quote = quote
    path = scenario.tickets()
    tickets = trader.read_csv(path, trader.TICKETS)
    tickets[0]["side"], tickets[1]["side"] = "SELL", "BUY"
    tickets[1]["ref_price"] = "1.5904"
    scenario.write_book(path.parent, tickets, target=(-1, 2))
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert [(trade.order.action, trade.order.lmtPrice) for trade in broker.submitted] == [
        ("SELL", 134.5), ("BUY", 1.59)]


def test_competing_market_data_session_refuses_spread(scenario):
    scenario.now = scenario.now.replace(day=4)
    broker = scenario.broker
    fresh_quote = broker.fresh_quote

    class BrokerError(Exception):
        code = 10197

    def quote(contract, *args):
        if contract.localSymbol == "CSCF7":
            raise BrokerError("No market data during competing live session")
        return fresh_quote(contract, *args)

    broker.fresh_quote = quote
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 2
    assert not broker.submitted
    assert scenario.command("export") == 0
    (path.parent / "signal_log.csv").unlink()
    paper_auto_report.report(scenario.run, [])
    summary = (scenario.run / "daily_summary.md").read_text(encoding="utf-8")
    assert "another IBKR session is using market data: log out of mobile/web during 15:55-17:00 ET" in summary


@pytest.mark.parametrize("legacy", [True, False])
def test_immediate_pricing_rejection_excluded_from_first_placement(scenario, legacy):
    broker = scenario.broker
    entry = scenario.tickets(book="diag_d1")
    assert scenario.command("place", "--tickets", str(entry)) == 0
    broker.expire({"CBF7": 1, "CSCF7": 2})
    assert scenario.command("export") == 0
    scenario.now = scenario.now.replace(day=3)

    def exit_tickets():
        path = scenario.tickets(book="diag_d1")
        tickets = trader.read_csv(path, trader.TICKETS)
        for ticket, side in zip(tickets, ("SELL", "BUY")):
            ticket.update(side=side, reason="time_exit", signal_bar_date="2026-12-01")
        scenario.write_book(path.parent, tickets, current=(1, -2), target=(0, 0), action="time_exit")
        return path

    path = exit_tickets()
    normal_place = broker.placeOrder

    def reject(contract, order):
        result = normal_place(contract, order)
        result.order.permId = 0
        result.orderStatus.status = "Cancelled"
        result.log.append(NS(errorCode=110, message="Error 110: minimum price variation"))
        broker.orders.clear()
        return result

    broker.placeOrder = reject
    assert scenario.command("place", "--tickets", str(path)) == 2
    ledger = scenario.runs.parent / "execution_ledger.json"
    batches = json.loads(ledger.read_text())
    batch = batches[-1]
    row, = batch["legs"][0]["orders"]
    assert (row["rejected"], row["terminal"], row["filled"], batch["done"]) == (True, True, 0, True)
    if legacy:
        batch["done"] = False
        row["terminal"] = False
        for key in ("rejected", "pricing_rejected", "broker_status", "error"):
            row.pop(key)
        ledger.write_text(json.dumps(batches))
    assert scenario.command("export", "--closing") == 0
    batches = json.loads(ledger.read_text())
    assert batches[-1]["done"] and batches[-1]["legs"][0]["orders"][0]["rejected"]
    (path.parent / "signal_log.csv").unlink()
    assert not paper_auto_report.report(scenario.run, batches)
    assert "excluded from placement count" in (scenario.run / "daily_summary.md").read_text(encoding="utf-8")
    scenario.next_day()
    broker.submitted.clear()
    broker.placeOrder = normal_place
    path = exit_tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert len(broker.submitted) == 2
    assert [(trade.order.action, trade.order.totalQuantity) for trade in broker.submitted] == [
        ("SELL", 1), ("BUY", 2)]
    batches = json.loads(ledger.read_text())
    assert [leg["orders"][0]["stage"] for leg in batches[-1]["legs"]] == [1, 1]


@pytest.mark.parametrize("delayed_type", [3, 4])
def test_error_354_falls_back_to_delayed_placement_and_summary(scenario, delayed_type):
    broker = scenario.broker
    broker.available_data = {3}
    original = broker.fresh_quote
    stamp = "2026-12-01T19:10:00+00:00"

    class NotSubscribed(Exception):
        code = 354

    def quote(contract, seconds, data_type):
        if data_type == 1:
            broker.data_requests.append((contract.localSymbol, seconds, data_type))
            raise NotSubscribed("API error 354")
        result = original(contract, seconds, data_type)
        result.marketDataType, result.time = delayed_type, stamp
        return result

    broker.fresh_quote = quote
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert [item[2] for item in broker.data_requests] == [1, 3, 1, 3]
    assert len(broker.submitted) == 2
    delayed = [row for row in scenario.audit() if row.get("outcome") == "delayed quote used"]
    assert [(row["data_type"], row["quote_timestamp"]) for row in delayed] == [(delayed_type, stamp)] * 2
    (path.parent / "signal_log.csv").unlink()
    paper_auto_report.report(scenario.run, [])
    summary = (scenario.run / "daily_summary.md").read_text(encoding="utf-8")
    assert f"delayed quote used · IBKR type {delayed_type} · {stamp}" in summary


def test_acknowledgement_timeout(monkeypatch):
    moments = iter((0, 16))
    monkeypatch.setattr(trader, "monotonic", lambda: next(moments))
    with pytest.raises(ValueError, match="acknowledgement missing"):
        trader.await_status(NS(isConnected=lambda: True), NS(orderStatus=NS(status="PendingSubmit")), {"Filled"})


def test_scheduled_placement_waits_for_target(scenario):
    scenario.now = scenario.now.replace(hour=13, minute=55)
    scenario.tickets()
    diag = scenario.run / "diag_d1"
    diag.mkdir()
    trader.mapping.write_csv(diag / "order_ticket.csv", trader.TICKETS, [])
    scenario.broker.isConnected = lambda: True

    def advance(seconds):
        assert not scenario.broker.submitted
        scenario.now += timedelta(seconds=seconds)

    scenario.broker.sleep = advance
    assert scenario.command("place", "--scheduled") == 0
    assert scenario.now.strftime("%H:%M") == "14:10"


def test_scheduled_placement_wait_is_bounded(scenario, monkeypatch):
    scenario.now = scenario.now.replace(hour=13, minute=50)
    scenario.tickets()
    scenario.broker.isConnected = lambda: True
    scenario.broker.sleep = lambda _: None
    ticks = iter((0, 0, 31))
    monkeypatch.setattr(auto, "monotonic", lambda: next(ticks))
    assert scenario.command("place", "--scheduled") == 2
    assert not scenario.broker.submitted
    assert "placement window" in scenario.audit()[-1]["message"]


@pytest.mark.parametrize(("requested", "reported", "tick_types", "error", "arrives", "snapshot"), [
    (1, 1, (1, 2), None, True, False),
    (1, 1, (66, 67), None, False, False),
    (3, 3, (66, 67), None, True, False),
    (3, 4, (66, 67), None, True, False),
    (1, 1, (), 354, False, False),
    (1, 1, (), 10197, False, False),
    (3, 3, (), None, True, True),
    (3, 4, (), None, True, True),
    (3, 3, (), 10197, False, True),
])
def test_stream_matches_tick_types_and_handles_subscription_errors(
    monkeypatch, requested, reported, tick_types, error, arrives, snapshot
):
    class Event:
        def __iadd__(self, callback):
            self.callback = callback
            return self

        def __isub__(self, callback):
            assert self.callback == callback
            self.callback = None
            return self

    class Transport:
        class Ticker:
            bid, ask, marketDataType = 1, 2, 1

        def __init__(self):
            self.wrapper = NS(tickers={}, ticker2ReqId={"mktData": {}})
            self.errorEvent = Event()
            self.cancelled = []
            self._ticker = self.Ticker()
            self._ticker.updateEvent = Event()
            self._ticker.marketDataType = reported

        def reqMarketDataType(self, data_type):
            assert data_type == requested

        def reqMktData(self, contract, **options):
            assert options.get("snapshot", False) == snapshot
            assert hash(contract) not in self.wrapper.tickers
            self.wrapper.ticker2ReqId["mktData"][self._ticker] = 1
            return self._ticker

        def sleep(self, _):
            if error:
                self.errorEvent.callback(1, error, "Not subscribed", None)
            self._ticker.ticks = [NS(tickType=item) for item in tick_types]
            self._ticker.updateEvent.callback(self._ticker)

        def cancelMktData(self, contract):
            self.cancelled.append(contract)

    monkeypatch.setitem(sys.modules, "ib_async", NS(IB=Transport, Contract=NS, Order=NS))
    times = iter((0, 0, 0, 2))
    monkeypatch.setattr(ib_paper_client, "monotonic", lambda: next(times))
    ib = ib_paper_client.make_client()
    contract = "CSCF7"
    ib.wrapper.tickers[hash(contract)] = "previous ticker"
    get_quote = (lambda: ib.delayed_snapshot(contract, 1)) if snapshot else (
        lambda: ib.fresh_quote(contract, 1, requested))
    if arrives:
        assert get_quote().bid == 1
    elif error == 10197:
        with pytest.raises(ib_paper_client.CompetingMarketDataSession, match="log out of mobile/web"):
            get_quote()
    else:
        with pytest.raises(TimeoutError, match="354" if error else "timeout"):
            get_quote()
    assert ib.cancelled == [contract]


def test_export_avoids_market_data_request(scenario):
    assert scenario.command("place", "--tickets", str(scenario.tickets())) == 0
    scenario.broker.data_requests.clear()
    assert scenario.command("export") == 0
    assert not scenario.broker.data_requests


def test_scheduled_placement_accepts_delayed_snapshot(scenario):
    scenario.now = scenario.now.replace(day=4)
    broker = scenario.broker
    original = broker.fresh_quote

    def quote(contract, seconds, data_type):
        if contract.localSymbol == "CSCF7":
            raise TimeoutError("No two-sided CSC stream")
        return original(contract, seconds, data_type)

    def snapshot(contract, seconds):
        assert contract.localSymbol == "CSCF7"
        return NS(bid=1.558, ask=1.563, last=1.561, marketDataType=3)

    broker.fresh_quote = quote
    broker.delayed_snapshot = snapshot
    scenario.tickets()
    diag = scenario.run / "diag_d1"
    diag.mkdir()
    trader.mapping.write_csv(diag / "order_ticket.csv", trader.TICKETS, [])
    assert scenario.command("place", "--scheduled") == 0
    assert [trade.contract.localSymbol for trade in broker.submitted] == ["CBF7", "CSCF7"]
    assert any(row.get("quote_source") == "snapshot" for row in scenario.audit())


def test_duplicate_order_ref_and_fill(scenario):
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert len(scenario.broker.submitted) == 2
    scenario.broker.expire({"CBF7": 1, "CSCF7": 2})
    assert scenario.command("export") == 0
    batches = json.loads((scenario.runs.parent / "execution_ledger.json").read_text())
    assert batches[0]["done"]
    assert paper_auto_report.expected_positions(batches) == {"CBF7": 1, "CSCF7": -2}


def test_requote_then_flatten_only_filled_quantity(scenario):
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    scenario.broker.expire({"CSCF7": 1})
    scenario.next_day()
    assert scenario.command("requote") == 0
    assert [trade.order.totalQuantity for trade in scenario.broker.orders] == [1, 1]
    assert all(trade.order.orderRef.endswith("-R1") for trade in scenario.broker.orders)
    scenario.broker.expire()
    scenario.next_day()
    assert scenario.command("flatten") == 0
    flatten, = scenario.broker.orders
    assert flatten.order.orderRef.endswith("-F1")
    assert (flatten.order.action, flatten.order.totalQuantity, flatten.order.lmtPrice, flatten.order.tif) == (
        "BUY", 1, 1.557, "DAY")
    scenario.broker.expire({"CSCF7": 1})
    assert scenario.command("export") == 0
    assert any(row.get("outcome") == "position not established" for row in scenario.audit())


def test_exit_crosses_spread_after_requote(scenario):
    scenario.broker.tick = 0.00025
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    scenario.broker.expire({"CBF7": 1, "CSCF7": 2})
    assert scenario.command("export") == 0
    scenario.next_day()
    path = scenario.tickets()
    tickets = trader.read_csv(path, trader.TICKETS)
    for ticket, side in zip(tickets, ("SELL", "BUY")):
        ticket.update(reason="exit", side=side)
    scenario.write_book(path.parent, tickets, current=(1, -2), target=(0, 0), action="exit")
    assert scenario.command("place", "--tickets", str(path)) == 0
    scenario.broker.expire()
    scenario.next_day()
    assert scenario.command("requote") == 0
    assert [trade.order.lmtPrice for trade in scenario.broker.orders] == [135.025, 1.557]
    scenario.broker.expire({"CSCF7": 1})
    scenario.next_day()
    scenario.broker.quote = NS(bid=134.9875, ask=135.05, last=135)
    assert scenario.command("flatten") == 0
    cb_cross, cross = scenario.broker.orders
    assert (cb_cross.order.action, cb_cross.order.lmtPrice) == ("SELL", 134.975)
    assert (cross.order.action, cross.order.totalQuantity, cross.order.lmtPrice) == ("BUY", 1, 1.559)
    scenario.broker.expire()
    assert scenario.command("export") == 2
    assert "residual exposure" in scenario.audit()[-1]["message"]


def test_auto_cancel_only_cancels_a_tracked_order_in_session(scenario):
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    ref = scenario.broker.orders[0].order.orderRef
    assert scenario.command("cancel", "--ticket-id", ref) == 0
    assert scenario.command("cancel", "--ticket-id", "unknown") == 2
    assert len(scenario.broker.cancelled) == 1


def test_requote_cancels_any_carried_day_orders_before_replacement(scenario):
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    assert scenario.command("export", "--closing") == 2
    scenario.next_day()
    assert scenario.command("requote") == 0
    assert len(scenario.broker.cancelled) == 2
    assert all(trade.order.orderRef.endswith("-R1") for trade in scenario.broker.orders)


def test_key_store_credential_manager(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    key = "db-fake-test"
    vault = NS(get_password=lambda service, account: key)
    monkeypatch.setattr(databento_key_store, "windows_vault", lambda: vault)
    assert databento_key_store.read_key() == key


def test_key_store_dpapi(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = tmp_path / "p010" / "databento.dpapi"
    path.parent.mkdir()
    path.write_text("fake DPAPI ciphertext")
    key = "db-fake-test"
    def read(command, **kwargs):
        assert key not in " ".join(command)
        assert kwargs["timeout"] == 15 and kwargs["capture_output"]
        return NS(returncode=0, stdout=key)
    monkeypatch.setattr(databento_key_store.subprocess, "run", read)
    assert databento_key_store.read_key() == key
    assert not capsys.readouterr().out


def test_missed_reject_and_entry_audit_order():
    missed = [NS(row=dict(bar_date="2026-11-25", action="none", block_reason="johansen_reject")),
              NS(row=dict(bar_date="2026-11-26", action="enter_long", block_reason=""))]
    assert [(row["bar_date"], row["block_reason"]) for row in daily_signal.missed_rows(missed)] == [
        ("2026-11-25", "johansen_reject"), ("2026-11-26", "missed_signal")]


def test_missed_stop_remains_valid_only_for_held_lots():
    replay = NS(roots=("CB", "CSC"), quantities=lambda _: (1, -2),
                series={root: NS(last_marks={symbol: 1}) for root, symbol in
                        (("CB", "CBF7"), ("CSC", "CSCF7"))},
                _order=lambda root, symbol, qty, reason, day: NS(product=root, symbol=symbol, qty=qty))
    actually_held = {"CBF7": 1, "CSCF7": -2}
    historical = NS(row=dict(action="stop", bar_date=date(2026, 11, 25)), expected=actually_held)
    result = NS(row=dict(action="none"), orders=[])
    daily_signal.recover_missed_exit(replay, result, [historical], {})
    assert not result.orders
    daily_signal.recover_missed_exit(replay, result, [historical], actually_held)
    assert result.row["action"] == "stop"
    assert ["CBF7", "CSCF7"] == [order.symbol for order in result.orders]
    assert [-1, 2] == [order.qty for order in result.orders]


def test_signal_cli_catches_up_in_order_without_stale_tickets(tmp_path, monkeypatch):
    cfg, _ = daily_signal.load_config(Path("src/config/paper/main.json"))
    cfg.update(evaluation_start="2025-01-06", warmup_observations=0)
    cfg["params"].update(in_sample=1, johansen_filter=False, halflife_filter_enabled=False)
    config_path = tmp_path / "main.json"
    config_path.write_text(json.dumps(cfg))

    def estimate(model, _):
        model._is_beta, model._is_mu, model._is_sigma = 1, log(100), 0.1

    monkeypatch.setattr(daily_signal.Model, "_estimate", estimate)
    bars = tmp_path / "bars.csv"
    with bars.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(daily_signal.BAR_FIELDS)
        for day, close in [(date(2025, 1, 6), 260), (date(2025, 1, 7), 230), (date(2025, 1, 8), 201)]:
            available = f"{day + timedelta(days=1)}T00:00:00Z"
            for root, symbol, px in [("CB", "CBG5", close), ("CSC", "CSCG5", 2)]:
                writer.writerow([root, symbol, f"{day}T00:00:00Z", available, available,
                                 "2025-02-01T18:00:00Z", px, 100, "XCME", "USD"])
    positions = tmp_path / "positions_input.csv"
    positions.write_text("as_of,local_symbol,qty,avg_cost\n")
    daily_signal.main(["--dated-bars", str(bars), "--config", str(config_path), "--pair", "CBCSC",
                       "--as-of", "2025-01-10", "--since", "2025-01-08", "--since-bar", "2025-01-06",
                       "--positions", str(positions), "--out-dir", str(tmp_path)])
    missed = paper_auto_report.rows(tmp_path / "catchup_signal_log.csv")
    assert [(row["bar_date"], row["action"], row["block_reason"]) for row in missed] == [
        ("2025-01-07", "enter_short", "missed_signal"), ("2025-01-08", "exit", "")]
    assert not paper_auto_report.rows(tmp_path / "order_ticket.csv")
    assert (tmp_path / "paired_bar_cursor.txt").read_text().strip() == "2025-01-08"


def test_closing_summary_reconciles_fake_broker(scenario):
    path = scenario.tickets()
    assert scenario.command("place", "--tickets", str(path)) == 0
    scenario.broker.expire()
    assert scenario.command("export", "--closing") == 0
    (path.parent / "signal_log.csv").unlink()
    state = json.loads((scenario.runs.parent / "execution_ledger.json").read_text())
    assert not paper_auto_report.report(scenario.run, state)
    summary = (scenario.run / "daily_summary.md").read_text(encoding="utf-8")
    assert "NAV snapshot 9739954 USD · received " in summary
    assert "NAV differences between snapshots are not P&L" in summary
    assert "IBKR Account · daily unavailable" in summary
    assert "Broker minus ledger position lots: zero" in summary


@pytest.mark.parametrize("fees_only", [False, True])
def test_pnl_export_and_report_use_broker_marks(scenario, amendment_evidence, fees_only):
    scenario.runs = amendment_evidence
    ledger = paper_auto_report.seed_ledger(scenario.runs)
    broker = scenario.broker
    contracts = [broker.contract_factory(localSymbol=symbol, exchange="CME", currency="USD")
                 for symbol in ("CBF7", "CSCF7")]
    contracts[0].conId, contracts[1].conId = 501, 502
    broker.positions = [NS(contract=contract, position=qty, avgCost=0)
                        for contract, qty in zip(contracts, (1, -2))]
    account, cb, csc = (-228.88, -22.96, -205.92) if fees_only else (-268.6, -20, -248.6)
    broker.reqPnL = lambda *_: NS(dailyPnL=-15, unrealizedPnL=account, realizedPnL=0)
    summary = broker.accountSummary()
    summary.append(NS(tag="UnrealizedPnL", currency="USD", value="-270", account=broker.accounts[0]))
    broker.accountSummary = lambda: summary
    broker.reqPnLSingle = lambda _acct, _model, conid: {
        501: NS(dailyPnL=-10, unrealizedPnL=cb, realizedPnL=0, position=1, value=27175),
        502: NS(dailyPnL=-5, unrealizedPnL=csc, realizedPnL=0, position=-2, value=-63500),
    }[conid]
    closed = []
    broker.cancelPnL = lambda *_: closed.append("account")
    broker.cancelPnLSingle = lambda _acct, _model, conid: closed.append(conid)
    assert scenario.command("export", "--closing") == 0
    assert closed == ["account", 501, 502]
    pnl = paper_auto_report.rows(scenario.run / "ibkr/ib_api_pnl.csv")
    assert [row["unrealizedPnL"] for row in pnl] == [str(account), str(cb), str(csc)]
    assert all(row["Timestamp"].endswith("+00:00") for row in pnl)
    tags = paper_auto_report.rows(scenario.run / "ibkr/account_summary.csv")
    assert [row["Value"] for row in tags] == [broker.equity, "-270", "unavailable"]
    assert tags[1]["Timestamp"].endswith("+00:00")
    assert tags[2]["Timestamp"] == "unavailable"
    assert not paper_auto_report.report(scenario.run, json.loads(ledger.read_text()))
    summary = (scenario.run / "daily_summary.md").read_text(encoding="utf-8")
    for item in ("daily -15", "average open fill cost 135.975", "average open fill cost 1.5825",
                 "mark 135.875", "commissions 8.88 USD", "unrealized -228.88 USD",
                 "Starting NAV of 1,000,000 is assumed"):
        assert item in summary
    assert ("reconciliation item for account" in summary) == (not fees_only)
    assert "net P&L -228.88 USD" in summary


def test_pnl_timeout_retains_only_observed_values(monkeypatch):
    calls = []
    broker = NS(reqPnL=lambda *_: NS(dailyPnL=-15, unrealizedPnL=float("nan"), realizedPnL=1.79e308),
                cancelPnL=lambda *_: calls.append("cancel"))
    session = NS(accounts=("DU9999999",), ib=broker, log=lambda *_, **__: None)
    session.request = lambda name, *args, **_: getattr(broker, name)(*args)
    row, = trader.export_pnl(session, [], seconds=0)
    assert (row["dailyPnL"], row["unrealizedPnL"], row["realizedPnL"]) == ("-15", "unavailable", "unavailable")
    assert calls == ["cancel"]


@pytest.mark.parametrize("reject_tags", [False, True])
def test_account_summary_requests_explicit_pnl_tags(monkeypatch, reject_tags):
    requests = []
    value = NS(tag="NetLiquidation", value="1000189.91", currency="USD", account="DU9999999")

    class Transport:
        def __init__(self):
            self.client = NS(getReqId=lambda: 42, reqAccountSummary=lambda *args: requests.append(args),
                             cancelAccountSummary=lambda request_id: requests.append(("cancel", request_id)))
            self.wrapper = NS(startReq=lambda request_id: request_id, acctSummary={"nav": value})

        def _run(self, future):
            if reject_tags:
                raise ValueError("Unsupported summary tags")
            assert future == 42

        def accountSummary(self):
            requests.append(("fallback",))
            return [value]

    monkeypatch.setitem(sys.modules, "ib_async", NS(IB=Transport, Contract=NS, Order=NS))
    assert ib_paper_client.make_client().accountSummary() == [value]
    assert requests[:2] == [(42, "All", "NetLiquidation,UnrealizedPnL,RealizedPnL"), ("cancel", 42)]
    assert requests[2:] == ([("fallback",)] if reject_tags else [])


def test_ledger_realized_uses_fill_basis_and_preserves_missing_commission(scenario, amendment_evidence):
    scenario.runs = amendment_evidence
    batches = json.loads(paper_auto_report.seed_ledger(scenario.runs).read_text())
    cb_leg = batches[0]["legs"][0]
    source = cb_leg["orders"][0]["fills"][0]
    closing = dict(source, ExecID="fake-close", DateTime="2026-12-01T19:10:00+00:00",
                   Side="SELL", TradePrice="136.975", Commission="")
    cb_leg["orders"].append(dict(ref="fake-close", side="SELL", filled=1, fills=[closing]))
    lots, realized, commissions, _ = paper_auto_report.paper_ledger_pnl.inventory(
        scenario.run, batches, paper_auto_report.rows)
    assert not lots["CBF7"]
    assert realized == Decimal("200")
    assert commissions is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 phase runner")
@pytest.mark.parametrize("recovery", ["none", "resume", "late", "timeout", "competing"])
def test_phase_runner_with_fake_commands(tmp_path, recovery):
    source = Path("scripts/paper/daily_auto.ps1")
    folder = tmp_path / "scripts/paper"
    folder.mkdir(parents=True)
    fake_notifications = source.read_text().replace(
        "function Send-PhaseNotification([string]$Message) {",
        "function Send-PhaseNotification([string]$Message) {\n    Write-PhaseLog \"Notification: $Message\"\n    return")
    (folder / source.name).write_text(fake_notifications)
    settings = tmp_path / "src/config/paper"
    settings.mkdir(parents=True)
    config = json.loads(Path("src/config/paper/automation.json").read_text())
    config.update(repo=str(tmp_path), python=sys.executable, start_date="2025-01-01")
    (settings / "automation.json").write_text(json.dumps(config))
    (folder / "run_daily.ps1").write_text("param([string]$RunDate)\nWrite-Output $RunDate\n")
    (folder / "databento_topup.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "flag = Path('fake-quote-called')\n"
        "if '--quote' in sys.argv and not flag.exists():\n"
        "    flag.touch()\n"
        "    raise SystemExit(22)\n")
    (folder / "ingest_topup.py").write_text(
        "import sys, time\n"
        f"if {recovery == 'timeout'!r}: time.sleep(8)\n"
        "if '--last-date' in sys.argv: print('2025-01-01')\n")
    (folder / "ib_paper_trader.py").write_text(
        "import sys, time\n"
        "from pathlib import Path\n"
        "if sys.argv[1] == 'recovery-window':\n"
        f"    if {recovery == 'late'!r}: raise SystemExit(2)\n"
        f"    print(int((time.time() + {3 if recovery == 'timeout' else 30}) * 1000))\n"
        "if sys.argv[1] == 'export':\n"
        "    (Path(sys.argv[sys.argv.index('--run-dir') + 1]) / 'ibkr').mkdir(exist_ok=True)\n"
        f"if {recovery == 'competing'!r} and sys.argv[1] == 'place':\n"
        f"    print({ib_paper_client.COMPETING_SESSION!r}, file=sys.stderr)\n"
        "    raise SystemExit(2)\n")
    (folder / "paper_auto_report.py").write_text("print('fake snapshot or report')\n")
    phases = ("premarket", "preclose", "postclose") if recovery == "none" else ("preclose", "postclose")
    for phase in phases:
        result = subprocess.run(
            [databento_key_store.POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(folder / source.name), "-Phase", phase],
            text=True, capture_output=True, timeout=30)
        reports = list((tmp_path / config["runs"]).glob(f"*/{phase}.log"))
        expected = int(recovery in {"late", "timeout", "competing"} and phase == "preclose")
        assert result.returncode == expected, (result.stderr, [path.read_text(encoding="utf-8-sig") for path in reports])
        phase_log, = reports
        assert f"Phase {phase} exit code {expected}" in phase_log.read_text(encoding="utf-8-sig")
    log_rows = paper_auto_report.rows(tmp_path / "data/paper/automation_log.csv")
    assert [(row["phase"], row["status"]) for row in log_rows] == [
        (phase, "error" if recovery in {"late", "timeout", "competing"} and phase == "preclose" else "ok")
        for phase in phases]
    run, = (tmp_path / config["runs"]).iterdir()
    if recovery in {"late", "timeout"}:
        assert not (run / "premarket.ready").exists()
        assert not (tmp_path / "fake-quote-called").exists()
        if recovery == "timeout":
            assert "Step exit code 124" in (run / "preclose.log").read_text(encoding="utf-8-sig")
    else:
        phase_log = run / ("premarket.log" if recovery == "none" else "preclose.log")
        log_text = phase_log.read_text(encoding="utf-8-sig")
        assert "Trying one day earlier" in log_text
        assert "Step exit code 22" in log_text
        if recovery == "resume":
            assert "Premarket recovery completed" in log_text
        if recovery == "competing":
            notification, = [line for line in log_text.splitlines() if "Notification:" in line]
            assert ib_paper_client.COMPETING_SESSION in notification


@pytest.mark.parametrize(("hour", "minute", "expected"), [(13, 49, 0), (13, 50, 2)])
def test_recovery_window_uses_broker_session(scenario, capsys, hour, minute, expected):
    scenario.now = scenario.now.replace(hour=hour, minute=minute)
    prior = scenario.runs / "2026-11-30"
    (prior / "main").mkdir(parents=True)
    (prior / "run_summary.md").touch()
    (prior / "main/signal_log.csv").write_text("contract_a,contract_b\nCBF7,CSCF7\n")
    assert scenario.command("recovery-window") == expected
    assert not scenario.broker.submitted
    if expected == 0:
        opens = scenario.now.replace(hour=13, minute=50)
        assert capsys.readouterr().out.strip() == str(int(opens.timestamp() * 1000))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Script Host launcher")
def test_hidden_launcher_propagates_phase_exit_code(tmp_path):
    launcher = tmp_path / "daily_auto_hidden.vbs"
    shutil.copyfile("scripts/paper/daily_auto_hidden.vbs", launcher)
    (tmp_path / "daily_auto.ps1").write_text("param([string]$Phase)\nif ($Phase -eq 'preclose') { exit 7 }\nexit 9\n")
    wscript = Path(databento_key_store.POWERSHELL).parents[2] / "wscript.exe"
    assert subprocess.run([str(wscript), "//B", "//Nologo", str(launcher), "preclose"],
                          timeout=20).returncode == 7


def adopted_d1_exit(scenario):
    """Ledger holding the D1 spread plus today's hand-entered exit tickets."""
    scenario.now = scenario.now.replace(month=12, day=4, hour=14, minute=10)
    folder = scenario.run / "diag_d1"
    folder.mkdir(parents=True)
    day = scenario.run.name
    base = dict(run_date=day, pair="CBCSC", version="diag_d1", exchange="CME", currency="USD",
                order_type="LMT", reason="time_exit", signal_bar_date="2026-12-01")
    tickets = [
        dict(base, ticket_id="DIAG-20261204-CBCSC-A-CBF7", leg="a", local_symbol="CBF7",
             multiplier=200, side="SELL", qty=1, ref_price=133.75),
        dict(base, ticket_id="DIAG-20261204-CBCSC-B-CSCF7", leg="b", local_symbol="CSCF7",
             multiplier=20000, side="BUY", qty=2, ref_price=1.56),
    ]
    scenario.write_book(folder, tickets, current=(1, -2), target=(0, 0), action="time_exit")
    signal, = paper_auto_report.rows(folder / "signal_log.csv")
    signal.update(bar_date="2026-12-01", z="-1.1", block_reason="")
    trader.mapping.write_csv(folder / "signal_log.csv", signal, [signal])
    entry = [dict(ticket=dict(local_symbol=symbol), orders=[dict(
        ref=f"DIAG-20261125-{symbol}", stage=1, date="2026-11-25", qty=abs(qty),
        side="BUY" if qty > 0 else "SELL", filled=abs(qty), terminal=True)]) for symbol, qty in
        (("CBF7", 1), ("CSCF7", -2))]
    ledger = scenario.runs.parent / "execution_ledger.json"
    ledger.write_text(json.dumps([dict(book="diag_d1", entry=True, date="2026-11-25", done=True,
                                       legs=entry)]), encoding="utf-8")
    broker = scenario.broker
    broker.positions = [NS(contract=broker.contract_factory(localSymbol=symbol, exchange="CME", currency="USD"),
                           position=qty, avgCost=0) for symbol, qty in (("CBF7", 1), ("CSCF7", -2))]
    for ticket in tickets:
        order = NS(orderId=0, permId=900 + len(broker.orders), clientId=0, orderRef=ticket["ticket_id"],
                   action=ticket["side"], totalQuantity=ticket["qty"], orderType="LMT", tif="DAY",
                   lmtPrice=ticket["ref_price"])
        broker.orders.append(broker.trade(broker.contract_factory(
            localSymbol=ticket["local_symbol"], exchange="CME", currency="USD"), order))
    return ledger


def test_unadopted_manual_exit_stops_export(scenario):
    adopted_d1_exit(scenario)
    assert scenario.command("export") == 2
    assert not scenario.broker.submitted


def test_adopted_manual_exit_is_tracked_without_new_orders(scenario):
    ledger = adopted_d1_exit(scenario)
    refs = paper_auto_report.adopt_manual(scenario.run, ledger)
    assert refs == ["DIAG-20261204-CBCSC-A-CBF7", "DIAG-20261204-CBCSC-B-CSCF7"]
    with pytest.raises(ValueError, match="outstanding"):
        paper_auto_report.adopt_manual(scenario.run, ledger)
    assert scenario.command("export") == 0
    assert scenario.command("place", "--scheduled") == 0
    assert not scenario.broker.submitted
    scenario.broker.expire({"CBF7": 1, "CSCF7": 2})
    for index, trade in enumerate(scenario.broker.completed):
        scenario.broker.executions.append(NS(contract=trade.contract, execution=NS(
            orderRef=trade.order.orderRef, orderId=0, permId=trade.order.permId, execId=f"X{index}",
            shares=trade.order.totalQuantity, side="SLD" if trade.order.action == "SELL" else "BOT",
            price=1, time=scenario.now), commissionReport=NS(execId=f"X{index}", commission=2.96,
                                                             currency="USD")))
    assert scenario.command("export", "--closing") == 0
    batch = json.loads(ledger.read_text(encoding="utf-8"))[-1]
    assert batch["done"] and all(order["terminal"] and order["filled"] == order["qty"]
                                 for leg in batch["legs"] for order in leg["orders"])
    assert not scenario.broker.submitted


def test_adoption_refuses_tickets_that_do_not_flatten(scenario):
    ledger = adopted_d1_exit(scenario)
    batches = json.loads(ledger.read_text(encoding="utf-8"))
    batches[0]["legs"][1]["orders"][0]["filled"] = 3
    ledger.write_text(json.dumps(batches), encoding="utf-8")
    with pytest.raises(ValueError, match="do not flatten"):
        paper_auto_report.adopt_manual(scenario.run, ledger)


def test_adopted_manual_exit_closing_report(scenario):
    ledger = adopted_d1_exit(scenario)
    paper_auto_report.adopt_manual(scenario.run, ledger)
    scenario.broker.expire()
    assert scenario.command("export", "--closing") == 0
    batches = json.loads(ledger.read_text(encoding="utf-8"))
    paper_auto_report.report(scenario.run, batches)
    assert (scenario.run / "daily_summary.md").is_file()
    assert all(order["terminal"] and not order["filled"]
               for leg in batches[-1]["legs"] for order in leg["orders"])

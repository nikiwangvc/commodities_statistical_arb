"""Build offline paper signals from published dated-contract bars."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import math
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.paper.diagnostic_flatten import FLAT_QTY, FLAT_REF, FLAT_SYMBOL
from src.strategies.base.config import WFAStrategyConfig
from src.strategies.base.estimation import EstimationMixin
from src.strategies.base.lifecycle import LifecycleMixin
from src.strategies.base.position import PositionManagementMixin
from src.strategies.base.signals import SignalExecutionMixin
from src.strategies.base.state import StateMixin
from src.strategies.base.stop_loss import StopLossMixin

LOG = logging.getLogger(__name__)
DAY = timedelta(days=1)
SIGNAL_FIELDS = """run_date version pair leg_a leg_b contract_a contract_b bar_date
z entry_z exit_z stop_z beta mu sigma halflife johansen_pass halflife_pass action
block_reason z_distance_to_entry current_qty_a current_qty_b target_qty_a target_qty_b
config_sha256 data_sha256 shadow_entry_bar_date shadow_entry_run_date shadow_entry_fill_date
shadow_entry_z shadow_evaluation_eligible main_has_priority""".split()
TICKET_FIELDS = """ticket_id run_date version pair leg local_symbol exchange currency
multiplier side qty order_type ref_price reason signal_bar_date""".split()
BAR_FIELDS = """product_root raw_symbol bar_interval_start_utc bar_interval_end_utc
metadata_known_at expiration close volume exchange currency""".split()
ACTIONS = {
    "long_spread": "enter_long", "short_spread": "enter_short", "exit": "exit",
    "stop_loss": "stop", "max_holding_period": "time_exit",
}
EXITS = {"exit", "stop", "time_exit"}
# IBKR venue codes for these three CME Group products; prices keep the input quote units.
EXCHANGES = {"CB": "CME", "CSC": "CME", "ZO": "CBOT"}


@dataclass(frozen=True)
class Mark:
    close: float
    volume: int
    expiry: date
    currency: str


@dataclass(frozen=True)
class Front:
    pre: str
    after: str
    index_price: float


class PublishedBars:
    """Load UTC daily bars and retain a digest of each published input prefix."""

    def __init__(self, paths, cutoff, roots, *, drop_weekends=True):
        frame = pd.concat([
            pd.read_csv(path, usecols=BAR_FIELDS, dtype=str, keep_default_na=False)
            for path in paths
        ], ignore_index=True)
        frame = frame[frame.product_root.isin(roots)].copy()
        start = pd.to_datetime(frame.bar_interval_start_utc, utc=True, format="mixed")
        end = pd.to_datetime(frame.bar_interval_end_utc, utc=True, format="mixed")
        known = pd.to_datetime(frame.metadata_known_at, utc=True, format="mixed")
        frame["day"] = start.dt.date
        frame["available"] = pd.concat([end, known], axis=1).max(axis=1).dt.ceil("D").dt.date
        frame = frame[(frame.available <= cutoff) & (frame.day < cutoff)]
        if drop_weekends:
            frame = frame[frame.day.map(date.weekday) < 5]
        frame = frame.drop_duplicates(BAR_FIELDS).sort_values(
            ["available", "day", "product_root", "raw_symbol"]
        )
        if frame.duplicated(["product_root", "raw_symbol", "day"]).any():
            raise ValueError("Conflicting published contract/date rows in dated bars")
        self.by_available = {}
        self.digests = {}
        digest = hashlib.sha256()
        for available, rows in frame.groupby("available", sort=False):
            digest.update(rows[BAR_FIELDS].to_csv(index=False, header=False, lineterminator="\n").encode())
            self.digests[available] = digest.hexdigest()
            published = self.by_available.setdefault(available, [])
            for row in rows.itertuples(index=False):
                mark = Mark(float(row.close), int(row.volume), date.fromisoformat(row.expiration[:10]), row.currency)
                if not math.isfinite(mark.close) or mark.close <= 0 or mark.volume < 0:
                    raise ValueError(f"Invalid price or volume for {row.raw_symbol} on {row.day}")
                published.append((row.product_root, row.day, row.raw_symbol, mark))

    def digest(self, as_of):
        known = [day for day in self.digests if day <= as_of]
        return self.digests[max(known)] if known else hashlib.sha256().hexdigest()


class Continuous:
    """T1 front selector, with a forward representation of its ratio adjustment."""

    def __init__(self):
        self.held = None
        self.expiries = {}
        self.common_closes = {}
        self.level_factor = 1.0
        self.fronts = {}
        self.last_day = None
        self.last_marks = {}

    def update(self, day, marks):
        if self.last_day is not None and day <= self.last_day:
            raise ValueError(f"Late dated bars for {day}. Rebuild with a consistent daily input history.")
        self.last_day = day
        for symbol, mark in marks.items():
            self.expiries.setdefault(symbol, mark.expiry)
            self.last_marks[symbol] = mark
        chain = sorted(self.expiries, key=lambda symbol: (self.expiries[symbol], symbol))
        if self.held is None:
            self.held = next(symbol for symbol in chain if self.expiries[symbol] >= day)
        pre = self.held
        # Track common closes even before a contract becomes front, for the T1 fallback.
        for old, new in zip(chain, chain[1:]):
            if old in marks and new in marks:
                self.common_closes[old, new] = marks[old].close / marks[new].close
        for new in chain[chain.index(pre) + 1:]:
            old = self.held
            expiry = self.expiries[old]
            crossover = (
                expiry - 60 * DAY <= day <= expiry and old in marks and new in marks
                and 0 < marks[old].volume < marks[new].volume
            )
            if not (crossover or day >= expiry - 5 * DAY):
                break
            ratio = self.common_closes.get((old, new))
            if ratio is None:
                raise ValueError(f"No common T1 calibration close for {old}/{new} by {day}")
            self.level_factor *= ratio
            self.held = new
        if self.held in marks:
            self.fronts[day] = Front(pre, self.held, marks[self.held].close * self.level_factor)


@dataclass(frozen=True)
class Decision:
    day: date
    action: str
    block: str
    z: float | None
    beta: float | None
    mu: float | None
    sigma: float | None
    halflife: float | None
    johansen_pass: bool | None
    halflife_pass: bool | None
    target: tuple[int, int]
    raw: tuple[float, float]


class Model(LifecycleMixin, EstimationMixin, SignalExecutionMixin, StopLossMixin,
            PositionManagementMixin, StateMixin):
    """Run native strategy mixins with no engine, accounts or order submission."""

    def __init__(self, cfg, pair, cap):
        mult_a, mult_b = pair["multipliers"]
        params = {key: val for key, val in cfg["params"].items() if key not in {"fee", "slippage"}}
        self.config = WFAStrategyConfig(mult_a=mult_a, mult_b=mult_b, integer_qty=False, **params)
        self.nav = cfg["account_notional"]
        self.paper_sizing = pair.get("paper_sizing") if cap else None
        self._init_state()
        self._prices_a, self._prices_b = [], []
        self.rec_windows, self.rec_signals = [], []
        self._cooling_off = False
        self._cooldown_z_sign = 0
        self._current_halflife = None
        self._halflife_is_mean_reverting = False
        self._has_sufficient_data_for_halflife = False

    def _get_nav(self):
        return self.nav

    def _append_record(self, *args):
        pass

    def _on_bar_processed(self, *args):
        pass

    def _do_enter_tranche(self, *args):
        pass

    def _do_exit_all(self, *args):
        pass

    def _enter_tranche(self, direction, qty_a, qty_b, day, z, price_a, price_b):
        # Quantities arrive unrounded from the native sizing formula.
        if self.paper_sizing:
            sizing = self.paper_sizing
            hedge_ratio = qty_b / qty_a
            qty_a = sizing["default_contracts_leg_a"]
            desired = qty_a * hedge_ratio
            if abs(round(desired) - desired) / desired > sizing["max_relative_hedge_rounding_error"]:
                qty_a = sizing["max_contracts_leg_a"]
            qty_b = round(qty_a * hedge_ratio)
            if not sizing["min_contracts_leg_b"] <= qty_b <= sizing["max_contracts_leg_b"]:
                self.block = "paper_size_out_of_range"
                return
        qty_a, qty_b = round(qty_a), round(qty_b)
        if min(qty_a, qty_b) < 1:
            self.block = "size_or_cap_reject"
            return
        super()._enter_tranche(direction, qty_a, qty_b, day, z, price_a, price_b)

    def _execute_signal(self, z, a, b, nav, day):
        before, held = len(self.rec_signals), bool(self._tranches)
        beta, mu, sigma, johansen = self.beta, self.mu, self.sigma, self.johansen_ok
        c = self.config
        prev = self._prev_z
        crossover = (prev > c.entry_z > z) or (prev < -c.entry_z <= z)
        super()._execute_signal(z, *self.raw, nav, day)
        reverting = not self._has_sufficient_data_for_halflife or self._halflife_is_mean_reverting
        fast = self._current_halflife is None or not 0 < c.max_halflife_days <= self._current_halflife
        halflife_pass = not c.halflife_filter_enabled or (reverting and fast)
        action = "hold" if held else "none"
        if len(self.rec_signals) > before:
            action = ACTIONS[self.rec_signals[-1]["action"]]
        elif crossover:
            guards = [
                (self._cooling_off, "cooldown"),
                (not johansen, "johansen_reject"),
                (c.halflife_filter_enabled and not reverting, "halflife_not_reverting"),
                (c.halflife_filter_enabled and not fast, "halflife_too_slow"),
                (held, "holding"),
                (abs(z) > c.stop_loss_z, "outside_stop"),
                ((z <= c.exit_z if prev > 0 else z >= -c.exit_z), "crossover_past_exit"),
            ]
            self.block = next((reason for blocked, reason in guards if blocked),
                              self.block or "size_or_cap_reject")
        else:
            self.block = "holding" if held else "no_crossover"
        self.decision = Decision(
            day, action, self.block, z, beta, mu, sigma, self._current_halflife,
            johansen, halflife_pass, (int(self._net_qty_a), int(self._net_qty_b)), self.raw,
        )

    def step(self, day, synthetic, raw):
        self.raw = raw
        self.block = ""
        self.decision = Decision(
            day, "none", "warmup_or_no_beta", None, None, None, None, None,
            None, None, (0, 0), raw,
        )
        self._process_wfa_bar(*synthetic, day)
        return self.decision


@dataclass(frozen=True)
class Instruction:
    product: str
    symbol: str
    qty: int
    reason: str
    signal_day: date
    ref_price: float
    currency: str


@dataclass
class DayResult:
    row: dict
    orders: list[Instruction]
    expected: dict[str, int]
    decision: Decision | None
    filled: list[Instruction]


class PaperReplay:
    """Publish D at D+1 and model fills at the next eligible observed close."""

    def __init__(self, cfg, pair, cap=True):
        self.cfg = cfg
        self.pair = pair
        self.roots = tuple(pair["assets"])
        self.series = {root: Continuous() for root in self.roots}
        self.model = Model(cfg, pair, cap)
        self.previous = []
        self.start = date.fromisoformat(cfg["evaluation_start"])
        self.warmup = cfg["warmup_observations"]
        self.started = False
        self.decision = None
        self.entry = None
        self.entry_fill_date = None
        self.positions = {}
        self.pending = []

    def _apply_pending(self, observed, paired):
        outstanding, filled = [], []
        for order in self.pending:
            ready = order.product in observed if order.reason == "roll" else paired
            if ready:
                filled.append(order)
                qty = self.positions.get(order.symbol, 0) + order.qty
                if qty:
                    self.positions[order.symbol] = qty
                else:
                    self.positions.pop(order.symbol, None)
            else:
                outstanding.append(order)
        self.pending = outstanding
        return filled

    def _order(self, product, symbol, qty, reason, day):
        mark = self.series[product].last_marks[symbol]
        return Instruction(product, symbol, qty, reason, day, mark.close, mark.currency)

    def _orders(self, day, decision, fronts):
        orders = []
        for index, root in enumerate(self.roots):
            series = self.series[root]
            held = [(s, q) for s, q in self.positions.items() if s in series.expiries]
            if decision and decision.action.startswith("enter_"):
                orders.append(self._order(root, fronts[root], decision.target[index], "entry", day))
            elif decision and decision.action in EXITS:
                orders.extend(self._order(root, symbol, -qty, decision.action, day) for symbol, qty in held)
            elif root in fronts and fronts[root] is not None:
                for old, qty in held:
                    new = fronts[root]
                    if old != new:
                        orders.extend([
                            self._order(root, old, -qty, "roll", day),
                            self._order(root, new, qty, "roll", day),
                        ])
        return orders

    def publish(self, run_date, published, data_hash, config_hash):
        day = run_date - DAY
        observed = {}
        for root, source_day, symbol, mark in published:
            if root not in self.series:
                continue
            if source_day != day:
                raise ValueError(f"Bars for {source_day} published on {run_date}; expected D+1 UTC bars")
            observed.setdefault(root, {})[symbol] = mark
        for root, marks in observed.items():
            self.series[root].update(day, marks)
        paired = all(day in series.fronts for series in self.series.values())
        filled = self._apply_pending(observed, paired)
        if any(order.reason == "entry" for order in filled):
            self.entry_fill_date = day
        decision = None
        fronts = {root: series.held for root, series in self.series.items()}
        if paired:
            synthetic = tuple(self.series[root].fronts[day].index_price for root in self.roots)
            raw = tuple(observed[root][fronts[root]].close for root in self.roots)
            if day < self.start:
                self.previous.append((day, synthetic, raw))
            else:
                if not self.started:
                    if len(self.previous) < self.warmup:
                        raise ValueError(
                            f"{self.pair['name']}: only {len(self.previous)} warm-up rows; need {self.warmup}"
                        )
                    for warmup in self.previous[len(self.previous) - self.warmup:]:
                        self.model.step(*warmup)
                    self.previous.clear()
                    self.started = True
                self.decision = decision = self.model.step(day, synthetic, raw)
        orders = [] if self.pending else self._orders(day, decision, fronts)
        self.pending.extend(orders)
        quantities = self.quantities(self.positions)
        target = self.quantities(self.positions_after(self.positions, self.pending))
        action = decision.action if decision else ("hold" if self.positions else "none")
        block = decision.block if decision else "no_new_paired_bar"
        if orders and all(order.reason == "roll" for order in orders):
            action, block = "roll", ""
        elif self.pending and not orders:
            action, block = ("hold" if self.positions else "none"), "awaiting_model_fill"
        last = self.decision
        if decision and decision.action.startswith("enter_"):
            self.entry = decision
            self.entry_fill_date = None
        z = last.z if last else None
        a, b = self.roots
        selected = dict(fronts)
        if decision and decision.action in EXITS:
            selected.update({order.product: order.symbol for order in orders})
        c = self.model.config
        row = {
            "run_date": run_date, "version": self.cfg["name"], "pair": self.pair["name"],
            "leg_a": a, "leg_b": b, "contract_a": selected[a], "contract_b": selected[b],
            "bar_date": last.day if last else None, "z": z,
            "entry_z": c.entry_z, "exit_z": c.exit_z, "stop_z": c.stop_loss_z,
            "beta": last.beta if last else None, "mu": last.mu if last else None,
            "sigma": last.sigma if last else None, "halflife": last.halflife if last else None,
            "johansen_pass": last.johansen_pass if last else None,
            "halflife_pass": last.halflife_pass if last else None,
            "action": action, "block_reason": block,
            "z_distance_to_entry": abs(abs(z) - c.entry_z) if z is not None else None,
            "current_qty_a": quantities[0], "current_qty_b": quantities[1],
            "target_qty_a": target[0], "target_qty_b": target[1],
            "config_sha256": config_hash, "data_sha256": data_hash,
        }
        window = self.cfg.get("shadow_evaluation")
        if window and not self.cfg["trade_in_paper"] and self.entry:
            entry_run = self.entry.day + DAY
            row.update(
                shadow_entry_bar_date=self.entry.day,
                shadow_entry_run_date=entry_run,
                shadow_entry_fill_date=self.entry_fill_date,
                shadow_entry_z=self.entry.z,
                shadow_evaluation_eligible=(
                    date.fromisoformat(window["start_run_date"]) <= entry_run
                    <= date.fromisoformat(window["end_run_date"])
                ),
            )
        if decision and decision.action in EXITS:
            self.entry = None
            self.entry_fill_date = None
        return DayResult(row, orders, dict(self.positions), decision, filled)

    def quantities(self, positions):
        return tuple(sum(qty for symbol, qty in positions.items() if symbol in self.series[root].expiries)
                     for root in self.roots)

    @staticmethod
    def positions_after(positions, orders):
        result = dict(positions)
        for order in orders:
            result[order.symbol] = result.get(order.symbol, 0) + order.qty
        return {symbol: qty for symbol, qty in result.items() if qty}

    def suppress(self, result, actual, reason, preserve_target=False):
        current = self.quantities(actual)
        result.row.update(action="hold" if actual else "none", block_reason=reason,
                          current_qty_a=current[0], current_qty_b=current[1])
        if not preserve_target:
            result.row.update(target_qty_a=current[0], target_qty_b=current[1])
        result.orders.clear()

    def reconcile(self, result, actual):
        if actual == result.expected:
            return
        LOG.warning("Position mismatch for %s %s: expected %s, actual %s. Tickets suppressed.",
                    self.cfg["name"], self.pair["name"], result.expected, actual)
        self.suppress(result, actual, "positions_mismatch")

    def reconcile_diagnostic(self, result, actual, main_has_priority=False):
        run_date = result.row["run_date"]
        start = date.fromisoformat(self.cfg["start_run_date"])
        if run_date < start:
            self.suppress(result, actual, "before_diagnostic_start")
            return
        if main_has_priority:
            self.suppress(result, actual, "main_has_priority")
            if actual and self.decision:
                result.row.update(action="flatten_for_main", target_qty_a=0, target_qty_b=0)
                for root in self.roots:
                    for symbol, qty in actual.items():
                        if symbol in self.series[root].last_marks:
                            result.orders.append(self._order(
                                root, symbol, -qty, "precedence", self.decision.day,
                            ))
            return
        target = self.positions_after(result.expected, self.pending)
        if run_date == start and not actual and target and self.decision:
            result.row.update(action="initial_sync", block_reason="", current_qty_a=0, current_qty_b=0)
            result.orders = self.entry_orders(target)
            return
        self.reconcile(result, actual)

    def entry_orders(self, target):
        return [
            self._order(root, symbol, qty, "entry", self.decision.day)
            for root in self.roots for symbol, qty in target.items()
            if symbol in self.series[root].last_marks
        ]


def read_signal(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        signals = list(csv.DictReader(source))
    if len(signals) != 1:
        raise ValueError(f"Expected one signal row in {path}")
    return signals[0]


def read_positions(path, as_of):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if not {"as_of", "local_symbol", "qty", "avg_cost"} <= set(frame):
        raise ValueError("positions_input.csv needs as_of, local_symbol, qty, avg_cost")
    if any(date.fromisoformat(val) != as_of for val in frame.as_of):
        raise ValueError("Position snapshot dates must equal --as-of")
    if frame.local_symbol.duplicated().any() or frame.local_symbol.str.strip().eq("").any():
        raise ValueError("Position local symbols must be unique and nonempty")
    result = {}
    for row in frame.itertuples():
        qty = float(row.qty)
        if not math.isfinite(qty) or not qty.is_integer():
            raise ValueError(f"Expected integer position for {row.local_symbol}")
        if qty:
            result[row.local_symbol] = int(qty)
    return result


TERMINAL_ORDER_STATUSES = {"filled", "cancelled", "canceled", "apicancelled", "rejected", "expired"}


def order_statuses(path, prefix):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not {"ticket_id", "side", "qty", "status"} <= set(reader.fieldnames or []):
            raise ValueError("pending_orders.csv needs ticket_id, side, qty, status")
        statuses = {}
        for row in reader:
            ticket = row["ticket_id"].strip()
            status = row["status"].strip().lower()
            if (not ticket.startswith(prefix) or ticket in statuses or not status
                    or row["side"].strip().upper() not in {"BUY", "SELL"}
                    or int(row["qty"]) <= 0):
                raise ValueError(f"Invalid or duplicate pending order {ticket}")
            if ticket == FLAT_REF and (row["side"].strip().upper(), int(row["qty"])) != ("BUY", FLAT_QTY):
                raise ValueError(f"Expected BUY {FLAT_QTY} for {FLAT_REF}")
            statuses[ticket] = status
        return statuses


def read_pending_orders(path, prefix):
    return any(status not in TERMINAL_ORDER_STATUSES for status in order_statuses(path, prefix).values())


def apply_amendment_flatten(replay, result, actual, status):
    if status is None:
        return False
    if status == "filled":
        if actual:
            raise ValueError(f"Filled {FLAT_REF} contradicts the D1 position snapshot")
        replay.suppress(result, actual, "amendment_1_flatten_filled")
        return True
    if not set(actual) <= {FLAT_SYMBOL} or not -FLAT_QTY <= actual.get(FLAT_SYMBOL, 0) <= 0:
        raise ValueError(f"{FLAT_REF} contradicts the D1 position snapshot")
    replay.suppress(result, actual, "amendment_1_flatten_unconfirmed")
    return True


def ticket_rows(result, pair, cfg=None):
    row = result.row
    prefix = (cfg or {}).get("ticket_prefix", "P-")
    for order in result.orders:
        index = pair["assets"].index(order.product)
        leg = ("a", "b")[index]
        identity = f"{row['run_date']}|{row['version']}|{row['pair']}|{leg}|{order.symbol}"
        if prefix == "P-":
            ticket_id = prefix + hashlib.sha256(identity.encode()).hexdigest()[:20]
        else:
            ticket_id = f"{prefix}{row['run_date']:%Y%m%d}-{row['pair']}-{leg.upper()}-{order.symbol}"
        yield {
            "ticket_id": ticket_id,
            "run_date": row["run_date"], "version": row["version"], "pair": row["pair"],
            "leg": leg, "local_symbol": order.symbol, "exchange": EXCHANGES[order.product],
            "currency": order.currency, "multiplier": pair["multipliers"][index],
            "side": "BUY" if order.qty > 0 else "SELL", "qty": abs(order.qty),
            "order_type": (cfg or {}).get("order_type", "MKT"),
            "ref_price": order.ref_price, "reason": order.reason,
            "signal_bar_date": order.signal_day,
        }


def write_csv(path, fields, rows, *, lineterminator="\r\n"):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator=lineterminator)
        writer.writeheader()
        writer.writerows(rows)


def load_config(path):
    data = path.read_bytes()
    return json.loads(data.decode("utf-8-sig")), hashlib.sha256(data).hexdigest()


def recover_missed_exit(replay, result, missed, actual):
    """Carry the earliest missed risk-off signal for lots still held."""
    for historical in missed:
        if historical.row["action"] not in EXITS:
            continue
        if not actual or any(qty * historical.expected.get(symbol, 0) <= 0
                             or abs(qty) > abs(historical.expected[symbol])
                             for symbol, qty in actual.items()):
            continue
        action = historical.row["action"]
        orders = [replay._order(root, symbol, -qty, action, historical.row["bar_date"])
                  for root in replay.roots for symbol, qty in actual.items()
                  if symbol in replay.series[root].last_marks]
        if len(orders) != len(actual):
            continue
        result.orders = orders
        result.row.update(action=action, block_reason="", target_qty_a=0, target_qty_b=0,
                          bar_date=historical.row["bar_date"])
        result.row.update(zip(("current_qty_a", "current_qty_b"), replay.quantities(actual)))
        for order in orders:
            leg = ("a", "b")[replay.roots.index(order.product)]
            result.row[f"contract_{leg}"] = order.symbol
        return


def missed_rows(results):
    for result in results:
        row = result.row
        if row["action"].startswith("enter_"):
            yield dict(row, block_reason="missed_signal")
        else:
            yield row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dated-bars", type=Path, required=True)
    parser.add_argument("--new-bars", type=Path, action="append", default=[])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--positions", type=Path,
                        help="Required for main and D1 (their own book only). Never accepted for shadow.")
    parser.add_argument("--pending-orders", type=Path, help="Outstanding orders for this traded book")
    parser.add_argument("--main-signal", type=Path, help="Today's main signal log for D1 precedence")
    parser.add_argument("--previous-main-signal", type=Path, help="Prior main log for an entry deferred by D1")
    parser.add_argument("--diagnostic-positions", type=Path, help="D1 positions to check before main trades")
    parser.add_argument("--diagnostic-pending-orders", type=Path, help="D1 orders to check before main trades")
    parser.add_argument("--pair", required=True, help="Pair represented by this isolated position snapshot")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True, help="UTC publication date")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--since", type=date.fromisoformat, help="Last completed run for this book")
    parser.add_argument("--since-bar", type=date.fromisoformat, help="Latest paired bar evaluated by that run")
    parser.add_argument("--previous-book-signal", type=Path, help="Prior completed signal for an unplaced exit")
    args = parser.parse_args(argv)
    if args.since and args.since >= args.as_of:
        parser.error("--since must precede --as-of")
    if args.since_bar and (not args.since or args.since_bar >= args.since):
        parser.error("--since-bar must precede --since")
    cfg, config_hash = load_config(args.config)
    pair = next((pair for pair in cfg["pairs"] if pair["name"] == args.pair), None)
    if pair is None:
        parser.error(f"Pair {args.pair} is missing from {args.config}")
    if cfg["trade_in_paper"] and args.positions is None:
        parser.error("--positions is required when trade_in_paper is true")
    if not cfg["trade_in_paper"] and (args.positions is not None or args.pending_orders is not None):
        parser.error("Shadow never accepts --positions or --pending-orders")
    diagnostic = cfg.get("version") == "diag_d1"
    if diagnostic and cfg.get("precedence") != "main_has_priority_flatten_d1_first":
        parser.error("D1 requires main_has_priority_flatten_d1_first precedence")
    if args.main_signal and not diagnostic:
        parser.error("--main-signal is for D1 only")
    if (args.diagnostic_positions or args.diagnostic_pending_orders
            or args.previous_main_signal) and cfg["name"] != "main":
        parser.error("D1 precedence snapshots are for the main run")
    # Hash the shared config's complete market-data input, including the other configured pair.
    roots = sorted({root for p in cfg["pairs"] for root in p["assets"]})
    data = PublishedBars([args.dated_bars, *args.new_bars], args.as_of, roots,
                         drop_weekends=cfg["drop_weekend_rows"])
    replay = PaperReplay(cfg, pair)
    missed = []
    for day, rows in data.by_available.items():
        if day < args.as_of:
            historical = replay.publish(day, rows, data.digest(day), config_hash)
            cursor = args.since_bar + DAY if args.since_bar else args.since
            if (cursor and day > cursor and historical.decision is not None
                    and historical.decision.day == day - DAY):
                missed.append(historical)
    result = replay.publish(args.as_of, data.by_available.get(args.as_of, []),
                            data.digest(args.as_of), config_hash)
    if args.positions is not None:
        actual = read_positions(args.positions, args.as_of)
        unknown = actual.keys() - set().union(*(series.last_marks for series in replay.series.values()))
        if diagnostic and unknown:
            parser.error(f"D1 positions contain unknown contracts: {', '.join(sorted(unknown))}")
        statuses = (order_statuses(args.pending_orders, cfg.get("ticket_prefix", "P-"))
                    if args.pending_orders else {})
        pending = any(status not in TERMINAL_ORDER_STATUSES for status in statuses.values())
        if diagnostic:
            main_has_priority = False
            if args.main_signal:
                signal = read_signal(args.main_signal)
                if (signal["run_date"] != args.as_of.isoformat()
                        or signal["version"] != "main" or signal["pair"] != args.pair):
                    parser.error("--main-signal must contain today's main signal for this pair")
                main_has_priority = signal.get("main_has_priority") == "True" or any(
                    int(signal[f"{state}_qty_{leg}"]) for state in ("target", "current") for leg in ("a", "b")
                )
                main_has_priority |= signal["block_reason"] == "pending_orders"
            amendment = apply_amendment_flatten(replay, result, actual, statuses.get(FLAT_REF))
            if not amendment:
                replay.reconcile_diagnostic(result, actual, main_has_priority)
        else:
            target = replay.positions_after(result.expected, replay.pending)
            result.row["main_has_priority"] = bool(actual or result.expected or target or pending)
            previous = read_signal(args.previous_main_signal) if args.previous_main_signal else {}
            if previous and (previous["run_date"] >= args.as_of.isoformat()
                             or previous["version"] != "main" or previous["pair"] != args.pair):
                parser.error("--previous-main-signal must contain a prior main signal for this pair")
            deferred = previous.get("block_reason") == "diagnostic_must_flatten"
            if deferred and not actual and target and replay.decision:
                result.row.update(action="enter_long" if result.row["target_qty_a"] > 0 else "enter_short",
                                  block_reason="", current_qty_a=0, current_qty_b=0)
                result.orders = replay.entry_orders(target)
            else:
                replay.reconcile(result, actual)
        if not (diagnostic and (amendment or main_has_priority)):
            carried = []
            if args.previous_book_signal and args.as_of >= date(2026, 12, 3):
                previous_book = read_signal(args.previous_book_signal)
                if (not args.since or previous_book["run_date"] != args.since.isoformat()
                        or previous_book["version"] != cfg["name"] or previous_book["pair"] != args.pair):
                    parser.error("--previous-book-signal must match the last completed book run")
                if (previous_book["action"] in EXITS and not previous_book["block_reason"]
                        and not any(int(previous_book[f"target_qty_{leg}"]) for leg in ("a", "b"))):
                    expected = {previous_book[f"contract_{leg}"]: int(previous_book[f"current_qty_{leg}"])
                                for leg in ("a", "b") if int(previous_book[f"current_qty_{leg}"])}
                    previous_book["bar_date"] = date.fromisoformat(previous_book["bar_date"])
                    carried.append(DayResult(previous_book, [], expected, None, []))
            recover_missed_exit(replay, result, carried + missed, actual)
        if pending and not (diagnostic and amendment):
            replay.suppress(result, actual, "pending_orders", preserve_target=True)
        diagnostic_open = args.diagnostic_positions and read_positions(args.diagnostic_positions, args.as_of)
        diagnostic_pending = (args.diagnostic_pending_orders
                              and read_pending_orders(args.diagnostic_pending_orders, "DIAG-"))
        if result.orders and (diagnostic_open or diagnostic_pending):
            replay.suppress(result, actual, "diagnostic_must_flatten", preserve_target=True)
        initial_d1 = diagnostic and args.as_of.isoformat() == cfg["start_run_date"]
        if args.since and not initial_d1 and any(
            order.reason == "entry" and order.signal_day < args.as_of - DAY for order in result.orders
        ):
            replay.suppress(result, actual, "missed_signal")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.out_dir / "signal_log.csv", SIGNAL_FIELDS, [result.row])
    if replay.decision:
        (args.out_dir / "paired_bar_cursor.txt").write_text(replay.decision.day.isoformat() + "\n", encoding="ascii")
    if args.since:
        write_csv(args.out_dir / "catchup_signal_log.csv", SIGNAL_FIELDS, missed_rows(missed))
    write_csv(args.out_dir / "order_ticket.csv", TICKET_FIELDS, ticket_rows(result, pair, cfg),
              lineterminator="\n" if diagnostic else "\r\n")


if __name__ == "__main__":
    main()

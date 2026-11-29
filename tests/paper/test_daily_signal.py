import csv
from datetime import date, timedelta
from math import log
from pathlib import Path

import pytest

from scripts.paper.daily_signal import (
    BAR_FIELDS, Mark, PaperReplay, PublishedBars, load_config, main, read_positions, ticket_rows,
)

DAY = timedelta(days=1)
START = date(2025, 1, 6)


@pytest.fixture
def paper(monkeypatch):
    cfg, _ = load_config(Path("src/config/paper/main.json"))
    cfg["evaluation_start"] = START.isoformat()
    cfg["warmup_observations"] = 0
    cfg["params"].update(in_sample=1, johansen_filter=False, halflife_filter_enabled=False)
    pair = cfg["pairs"][0]
    replay = PaperReplay(cfg, pair)
    model = replay.model

    def estimate(_):
        model._is_beta = 1
        model._is_mu = log(100)
        model._is_sigma = 0.1

    # Deterministic native crossover, stop and exit decisions with a fixed fit.
    monkeypatch.setattr(model, "_estimate", estimate)
    return replay


def publish(paper, day, cb, old_volume=100, new_volume=10):

    marks = [
        ("CB", day, "CBG5", Mark(cb, old_volume, date(2025, 2, 1), "USD")),
        ("CB", day, "CBH5", Mark(cb + 10, new_volume, date(2025, 3, 1), "USD")),
        ("CSC", day, "CSCG5", Mark(2, 100, date(2025, 2, 1), "USD")),
    ]
    return paper.publish(day + DAY, marks, "data", "config")


def enter(paper):
    publish(paper, START, 260)  # z = log(1.3) / 0.1 > 2
    return publish(paper, START + DAY, 230)  # z crosses inward, remains above exit_z


def test_no_signal(paper):
    result = publish(paper, START, 260)
    assert result.row["action"] == "none"
    assert result.row["block_reason"] == "no_crossover"
    assert result.row["z_distance_to_entry"] > 0
    assert not result.orders


def test_entry(paper):
    result = enter(paper)
    assert result.row["action"] == "enter_short"
    orders = list(ticket_rows(result, paper.pair))
    assert [(row["local_symbol"], row["side"], row["qty"]) for row in orders] == [
        ("CBG5", "SELL", 1), ("CSCG5", "BUY", 1)
    ]
    assert result.row["current_qty_a"] == 0
    assert result.row["target_qty_a"] == -1
    assert result.row["target_qty_b"] == 1


def test_exit(paper):
    enter(paper)
    result = publish(paper, START + 2 * DAY, 201)
    assert result.row["action"] == "exit"
    assert result.expected == {"CBG5": -1, "CSCG5": 1}
    assert [(o.symbol, o.qty, o.reason) for o in result.orders] == [
        ("CBG5", 1, "exit"), ("CSCG5", -1, "exit"),
    ]


def test_roll(paper):
    enter(paper)
    switched = publish(paper, START + 2 * DAY, 230, new_volume=101)
    assert switched.row["action"] == "roll"
    assert switched.row["contract_a"] == "CBH5"
    assert [(o.symbol, o.qty, o.reason) for o in switched.orders] == [
        ("CBG5", 1, "roll"), ("CBH5", -1, "roll"),
    ]
    assert switched.row["current_qty_a"] == switched.row["target_qty_a"] == -1
    assert paper.series["CB"].fronts[START + 2 * DAY].pre == "CBG5"


def test_positions_mismatch(paper, tmp_path, caplog):
    result = enter(paper)
    path = tmp_path / "positions_input.csv"
    path.write_text("as_of,local_symbol,qty,avg_cost\n2025-01-08,CBG5,-1,230\n")
    paper.reconcile(result, read_positions(path, START + 2 * DAY))
    assert "Position mismatch" in caplog.text
    assert result.row["block_reason"] == "positions_mismatch"
    assert result.row["current_qty_a"] == result.row["target_qty_a"] == -1
    assert not result.orders


def test_sizing_uses_two_lots_to_limit_hedge_rounding_error(paper):
    model = paper.model
    model._is_beta = 1
    model._enter_tranche(-1, 100, 150, START, 1.5, 230, 2)
    assert (model.net_qty_a, model.net_qty_b) == (-2, 3)


def test_sizing_rejects_second_leg_over_cap(paper, monkeypatch):
    publish(paper, START, 260)
    # Keep z on the chosen side of the band, but force a large size ratio.
    import src.strategies.base.signals as signals

    monkeypatch.setattr(signals, "dollar_neutral_qty", lambda **kwargs: (10, 90))
    result = publish(paper, START + DAY, 230)
    assert result.row["action"] == "none"
    assert result.row["block_reason"] == "paper_size_out_of_range"
    assert not result.orders


def test_future_rows_do_not_change_published_prefix(paper, tmp_path):
    history, new = tmp_path / "history.csv", tmp_path / "new.csv"
    for path, day, close in ((history, START, 260), (new, START + DAY, 230)):
        publication = f"{day + DAY}T00:00:00Z"
        rows = [
            [product, symbol, f"{day}T00:00:00Z", publication, publication,
             "2025-02-01T18:00:00Z", value, 100, "XCME", "USD"]
            for product, symbol, value in (("CB", "CBG5", close), ("CSC", "CSCG5", 2))
        ]
        with path.open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(BAR_FIELDS)
            writer.writerows(rows)
    cutoff = START + DAY
    short = PublishedBars([history], cutoff, paper.roots)
    extended = PublishedBars([history, new], cutoff, paper.roots)
    assert short.digest(cutoff) == extended.digest(cutoff)
    assert short.by_available == extended.by_available
    assert set(extended.by_available) == {cutoff}


def test_shadow_excludes_pre_window_entry_through_exit(paper):
    paper.cfg.update(trade_in_paper=False, shadow_evaluation={
        "start_run_date": (START + 3 * DAY).isoformat(),
        "end_run_date": (START + 10 * DAY).isoformat(),
    })
    result = enter(paper)
    assert result.row["shadow_entry_bar_date"] == START + DAY
    assert result.row["shadow_entry_run_date"] == START + 2 * DAY
    assert result.row["shadow_evaluation_eligible"] is False
    result = publish(paper, START + 2 * DAY, 201)
    assert result.row["action"] == "exit"
    assert result.row["shadow_entry_fill_date"] == START + 2 * DAY
    assert result.row["shadow_evaluation_eligible"] is False


def test_shadow_rejects_positions(tmp_path):
    with pytest.raises(SystemExit) as error:
        main(["--dated-bars", "unused", "--config", "src/config/paper/shadow.json",
              "--pair", "CBCSC", "--as-of", "2026-11-25", "--out-dir", str(tmp_path),
              "--positions", "unused"])
    assert error.value.code == 2


def test_diagnostic_precedence_flattens_actual_lots(paper):
    paper.cfg["start_run_date"] = START.isoformat()
    enter(paper)
    result = publish(paper, START + 2 * DAY, 230)
    paper.reconcile_diagnostic(result, {"CBG5": -1}, main_has_priority=True)
    assert result.row["action"] == "flatten_for_main"
    assert result.row["target_qty_a"] == result.row["target_qty_b"] == 0
    assert [(o.symbol, o.qty, o.reason) for o in result.orders] == [("CBG5", 1, "precedence")]


@pytest.fixture
def diagnostic_cli(tmp_path):
    bars = Path("C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/"
                "eligible_dated_contract_bars_through_latest.csv.gz")
    if not bars.is_file():
        pytest.skip("Local Databento archive required for the Day 1 reproduction")
    positions = tmp_path / "positions_input.csv"
    positions.write_text("as_of,local_symbol,qty,avg_cost\n")
    return ["--dated-bars", str(bars), "--config", "src/config/paper/diag_d1.json",
            "--pair", "CBCSC", "--out-dir", str(tmp_path), "--positions", str(positions)]


def test_diagnostic_initial_sync_reproduces_day_one_ticket_bytes(diagnostic_cli, tmp_path):
    main([*diagnostic_cli, "--as-of", "2026-11-25"])
    expected = (
        b"ticket_id,run_date,version,pair,leg,local_symbol,exchange,currency,multiplier,"
        b"side,qty,order_type,ref_price,reason,signal_bar_date\n"
        b"DIAG-20261125-CBCSC-A-CBF7,2026-11-25,diag_d1,CBCSC,a,CBF7,CME,USD,200,BUY,1,LMT,135.0,entry,2026-11-24\n"
        b"DIAG-20261125-CBCSC-B-CSCF7,2026-11-25,diag_d1,CBCSC,b,CSCF7,CME,USD,20000,SELL,2,LMT,1.558,entry,2026-11-24\n"
    )
    assert (tmp_path / "order_ticket.csv").read_bytes() == expected
    with (tmp_path / "signal_log.csv").open() as source:
        assert next(csv.DictReader(source))["action"] == "initial_sync"


def test_diagnostic_gtc_suppresses_new_tickets(diagnostic_cli, tmp_path):
    pending = tmp_path / "pending_orders.csv"
    pending.write_text("ticket_id,side,qty,status\nDIAG-20261125-CBCSC-A-CBF7,BUY,1,Submitted\n")
    for date_string in ("2026-11-25", "2026-11-26"):
        main([*diagnostic_cli, "--as-of", date_string, "--pending-orders", str(pending)])
        with (tmp_path / "order_ticket.csv").open() as source:
            assert list(csv.DictReader(source)) == []
        with (tmp_path / "signal_log.csv").open() as source:
            assert next(csv.DictReader(source))["block_reason"] == "pending_orders"



def test_diagnostic_flatten_uses_confirmed_position(diagnostic_cli, tmp_path):
    pending = tmp_path / "pending_orders.csv"
    positions = tmp_path / "positions_input.csv"
    command = [*diagnostic_cli, "--as-of", "2026-11-30", "--pending-orders", str(pending)]
    for status, qty, reason in (
        ("Submitted", -2, "amendment_1_flatten_unconfirmed"),
        ("Cancelled", -1, "amendment_1_flatten_unconfirmed"),
        ("Filled", 0, "amendment_1_flatten_filled"),
    ):
        positions.write_text("as_of,local_symbol,qty,avg_cost\n"
                             + (f"2026-11-30,CSCF7,{qty},0\n" if qty else ""))
        pending.write_text("ticket_id,side,qty,status\n"
                           f"DIAG-20261125-CBCSC-FLAT-CSCF7,BUY,2,{status}\n")
        main(command)
        with (tmp_path / "signal_log.csv").open() as source:
            row = next(csv.DictReader(source))
        assert row["block_reason"] == reason
        assert int(row["current_qty_b"]) == int(row["target_qty_b"]) == qty
        with (tmp_path / "order_ticket.csv").open() as source:
            assert list(csv.DictReader(source)) == []

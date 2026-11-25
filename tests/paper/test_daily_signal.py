import csv
from datetime import date, timedelta
from math import log
from pathlib import Path

import pytest

from scripts.paper.daily_signal import (
    BAR_FIELDS, Mark, PaperReplay, PublishedBars, load_config, read_positions, ticket_rows,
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

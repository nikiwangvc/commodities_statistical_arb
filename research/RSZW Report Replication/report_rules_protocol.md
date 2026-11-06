# Entry-only report-text revision — stop unchanged

The existing `results/` remains the completed gold-method baseline. New outputs are
in `results_entry_only/`. The user explicitly authorized changing entry only; the
original spread-level z stop, risk sizing, filters and training boundaries remain
unchanged. This is not a complete literal implementation of every PDF rule.

## Entry

Use current absolute z strictly greater than 2 and a one-observation reduction
in absolute z on the same side of zero. For example, 3.0 → 2.7 enters short;
2.2 → 1.9 does not enter. Compare consecutive observations using the same
estimated beta, mean and sigma; recompute the preceding z after each refit.
The one-observation definition is an explicit interpretation, not an equation
provided by the PDF. Normal cointegration and position-state gates still apply.

## Stop: unresolved in the PDF

The original code uses absolute spread-level z > 4. The PDF instead refers to
four sigma of the in-sample spread return distribution. It does not specify:

- the exact spread-return definition (a log spread can cross zero, so a
  percentage change in the spread itself is not a safe default);
- whether to compare a daily adverse change, cumulative adverse change since
  entry, or actual monetary loss to the threshold;
- whether sigma is centered and how the holding horizon affects scaling;
- whether the anchor is signal price or actual fill price.

A candidate interpretation was sent to the user for clarification: in-sample
sample standard deviation of daily log-spread differences, multiplied by four,
against cumulative adverse log-spread movement since entry, fixed while held.
The user did not authorize adopting that candidate formula. It is NOT enabled.
No new stop formula is represented as the original author's implementation.

Once the definition is settled, position sizing must use the same stop distance
instead of the old `(4−2) × spread-level sigma` formula. Preserve the existing
baseline and save the new strategy, specification and outputs separately.

## Active revision

Run `python "research/RSZW Report Replication/run.py" backtest --output <new-dir>`.
Validate with `python "research/RSZW Report Replication/run.py" validate-entry <new-dir>`.
The old baseline and new run use the same input snapshots and effective
parameters. Only signal block 6 differs; previous z is computed under the
current fit to prevent a refit discontinuity from masquerading as reversion.

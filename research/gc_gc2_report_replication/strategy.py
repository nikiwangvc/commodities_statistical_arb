"""Reuse the native timing fix; add estimation diagnostics without changing signals."""
import json
from pathlib import Path

import pandas as pd

from research.gc_gc2_timing_fix.strategy import (
    WFABacktestStrategy as TimingCorrectedStrategy,
    WFAStrategyConfig,
    completed_bars,
)


class WFABacktestStrategy(TimingCorrectedStrategy):
    def __init__(self, config):
        super().__init__(config)
        self.estimation_audit = []

    def _on_estimate_updated(self):
        super()._on_estimate_updated()
        window = self.timing_decisions[-self.config.in_sample:]
        self.estimation_audit.append(dict(
            date=pd.Timestamp(window[-1]["gc_source_ns"], unit="ns", tz="UTC").date(),
            training_start=pd.Timestamp(window[0]["gc_source_ns"], unit="ns", tz="UTC").date(),
            training_end=pd.Timestamp(window[-1]["gc_source_ns"], unit="ns", tz="UTC").date(),
            observations=len(window), bar_number=self._current_n,
            johansen_ok=self._johansen_ok, beta=self._is_beta, mu=self._is_mu, sigma=self._is_sigma))

    def export_timing_audit(self, output_dir):
        super().export_timing_audit(output_dir)
        pd.DataFrame(self.estimation_audit).to_csv(Path(output_dir)/"estimation_audit.csv", index=False)
        (Path(output_dir)/"model_window_records.json").write_text(json.dumps(self.rec_windows, default=str, indent=2)+"\n")


WFAStrategy = WFABacktestStrategy

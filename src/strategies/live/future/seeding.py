"""WFALiveFutureStrategySeeding — price buffer seeding + chart init mixin.

...

"""

from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from src.analysis.zscore_chart import backfill_gap_bars, write_zscore_json, make_chart_renderer


log = logging.getLogger(__name__)


class WFALiveFutureStrategySeeding:
    """Price buffer seeding and chart initialisation for futures live strategy."""

    # ── seed price buffers from freshly-built continuous series ──────────

    def seed_price_buffers(
        self,
        df_a:        pd.DataFrame,
        df_b:        pd.DataFrame,
        monitor_dir: Optional[str] = None,
    ) -> None:
        """Seed the price buffers from ratio-adjusted DataFrames without estimating.

        The price buffers are filled so that the **first** new daily bar
        dispatched by the live 5-min handler completes ``in_sample`` bars and
        triggers ``_estimate()`` naturally through ``_process_wfa_bar``.

        Behaviour
        ---------
        * **Restart (DB params exist)** — load the full ``in_sample`` bars and
          restore ``_current_n`` from the DB.  β/μ/σ are already set by
          ``_reconcile()``; ``_on_estimate_updated`` is NOT called here, so no
          chart init is triggered.  The chart renderer is set up by the runner
          for restart cases.

        * **First-ever run (no DB params)** — load ``in_sample − 1`` bars so
          the next ``_process_wfa_bar`` call completes the window and fires
          ``_estimate()``.  ``_on_estimate_updated`` then calls
          ``_init_chart_zscores`` to write 120 historical z-score rows and wire
          the chart renderer.

        The raw DataFrames are saved on the strategy so ``_init_chart_zscores``
        can reference them later without needing to pass them through the call
        chain.

        Call after ``_reconcile()`` so the guards can inspect restored state.
        """
        def _normalize(df: pd.DataFrame) -> pd.DataFrame:
            if "date" in df.columns:
                df = df.set_index("date")
            df.index = pd.to_datetime(df.index).normalize()
            df = df.sort_index()
            if "Close" not in df.columns and "close" in df.columns:
                df = df.rename(columns={"close": "Close"})
            elif "Close" not in df.columns:
                df.columns = [c.capitalize() for c in df.columns]
            return df[["Close"]].dropna()

        da = _normalize(df_a.copy())
        db = _normalize(df_b.copy())

        common = da.index.intersection(db.index)
        # Exclude today's bar — it may be incomplete (intraday price, not EOD close).
        today_utc = pd.Timestamp.utcnow().normalize()
        if common.tz is None:
            today_utc = today_utc.tz_localize(None)
        common = common[common < today_utc]

        if len(common) < self.config.in_sample:
            log.warning(
                "[%s] seed_price_buffers: only %d common bars (need %d) "
                "— skipping seed.",
                self._sid, len(common), self.config.in_sample,
            )
            return

        # Retain DataFrames for price lookup during _seed_prev_z
        self._seed_df_a   = da
        self._seed_df_b   = db
        self._monitor_dir = monitor_dir

        # bar_count restored by _reconcile(); 0 on first-ever run.
        reconciled_n = self._current_n

        if self._is_beta is not None:
            # ── restart: DB params exist ──────────────────────────────────
            # Fill the full in_sample window; estimation is already done.
            # _last_processed_date is already loaded from DB in _reconcile(),
            # so do NOT overwrite it with seed data.
            seed_common = common[-self.config.in_sample:]
            self._prices_a = list(da.loc[seed_common, "Close"].astype(float))
            self._prices_b = list(db.loc[seed_common, "Close"].astype(float))
            self._current_n = max(reconciled_n, self.config.in_sample)

            if self._tranches:
                log.info(
                    "[%s] Seed: kept DB params (open position) "
                    "β=%.4f μ=%.4f σ=%.6f bars=%d",
                    self._sid, self._is_beta, self._is_mu, self._is_sigma,
                    self._current_n,
                )
            else:
                oos_bar_idx      = self._current_n - self.config.in_sample
                bars_into_window = oos_bar_idx % self.config.out_of_sample
                bars_until_next  = (self.config.out_of_sample - bars_into_window) % self.config.out_of_sample
                if bars_until_next == 0:
                    bars_until_next = self.config.out_of_sample
                log.info(
                    "[%s] Seed: kept DB params (next OOS in %d bars) "
                    "β=%.4f μ=%.4f σ=%.6f bars=%d",
                    self._sid, bars_until_next,
                    self._is_beta, self._is_mu, self._is_sigma,
                    self._current_n,
                )
            # Chart renderer for restarts is wired by the runner (not here).
        else:
            # ── first-ever run: no DB params ──────────────────────────────
            # Load the full in_sample window and estimate immediately at startup
            # so that β/μ/σ are always available before the first live poll.
            # _last_processed_date is set to common[-2] (second-to-last bar) so
            # the runner's _last_daily_date[sym] = common[-2].date().  On the
            # first 5-min poll, bars[-2].date == common[-1].date() is strictly
            # newer, so Section A fires and dispatches common[-1] through the
            # strategy — no signal is lost on restart.
            seed_common = common[-self.config.in_sample:]
            self._prices_a = list(da.loc[seed_common, "Close"].astype(float))
            self._prices_b = list(db.loc[seed_common, "Close"].astype(float))
            # _last_processed_date = common[-2] so common[-1] stays "pending"
            # and is dispatched by the runner on the first live poll.
            self._last_processed_date = seed_common[-2].date()
            self._current_n = self.config.in_sample
            # Run estimation immediately with the full window.
            self._estimate(self.config.in_sample)
            # Persist last processed date to DB immediately after estimation
            self._store.set_last_bar_date(self._sid, self._last_processed_date.isoformat())
            log.info(
                "[%s] Seed: %d bars loaded (first-ever run — "
                "estimated at startup, common[-1]=%s pending for first live poll).",
                self._sid, len(self._prices_a), seed_common[-1].date(),
            )
            # Initialise chart with bars up to _last_processed_date (common[-2]);
            # common[-1] will be written by the strategy on the first live poll.
            if self._is_beta is not None:
                self._init_chart_zscores()

        # Seed _prev_z from DB-first, then fallback to price-buffer calculation.
        if not self._prev_z_seeded and self._last_processed_date is not None and self._is_beta is not None:
            z_seeded = False
            try:
                est = self._store.load_estimation(self._sid)
                if est and est.get("last_z_score") is not None:
                    self._prev_z = float(est["last_z_score"])
                    self._prev_z_seeded = True
                    z_seeded = True
                    log.info(
                        "[%s] Seeded _prev_z=%.4f from DB last_z_score",
                        self._sid, self._prev_z,
                    )
            except Exception as e:
                log.warning("[%s] DB _prev_z load failed: %s", self._sid, e)

            if not z_seeded:
                try:
                    ts = pd.Timestamp(self._last_processed_date)
                    # Align timezone if index is tz-aware
                    if self._seed_df_a.index.tz is not None and ts.tzinfo is None:
                        ts = ts.tz_localize(self._seed_df_a.index.tz)
                    elif self._seed_df_a.index.tz is None and ts.tzinfo is not None:
                        ts = ts.tz_localize(None)
                    pa = float(self._seed_df_a.loc[ts, "Close"])
                    pb = float(self._seed_df_b.loc[ts, "Close"])
                    from src.engine.data.math_utils import log_spread, zscore_frozen
                    spread = log_spread(pa, pb, self._is_beta)
                    z = zscore_frozen(spread, self._is_mu, self._is_sigma)
                    self._prev_z = z
                    self._prev_z_seeded = True
                    log.info(
                        "[%s] Seeded _prev_z=%.4f from last_processed_date=%s "
                        "(pa=%.6f pb=%.6f β=%.4f μ=%.6f σ=%.8f spread=%.6f)",
                        self._sid, z, self._last_processed_date,
                        pa, pb, self._is_beta, self._is_mu, self._is_sigma, spread,
                    )
                except Exception as e:
                    log.warning("[%s] _prev_z seeding failed: %s", self._sid, e)

        log.info(
            "[%s] seed_price_buffers complete: %d bars seeded, last_date=%s, "
            "beta=%s  mu=%s  sigma=%s",
            self._sid, len(self._prices_a), self._last_processed_date,
            f"{self._is_beta:.4f}" if self._is_beta is not None else "None",
            f"{self._is_mu:.4f}"   if self._is_mu   is not None else "None",
            f"{self._is_sigma:.6f}" if self._is_sigma is not None else "None",
        )

    # ── post-estimate hook: chart init on first estimation ────────────────

    def _on_estimate_updated(self) -> None:
        """Persist estimation state to DB."""
        super()._on_estimate_updated()

    def _init_chart_zscores(self) -> None:
        """Backfill 120 historical z-score rows and wire the chart renderer.

        Called exactly once — immediately after the first Johansen estimation
        fires on a first-ever run (no prior DB params).  Uses the seed
        DataFrames retained by ``seed_price_buffers``.
        """
        if self._monitor_dir is None or self._seed_df_a is None or self._seed_df_b is None:
            log.warning(
                "[%s] _init_chart_zscores: seed data unavailable — chart not initialised.",
                self._sid,
            )
            return
        try:
            n_written = backfill_gap_bars(
                strategy    = self,
                df_a        = self._seed_df_a,
                df_b        = self._seed_df_b,
                monitor_dir = self._monitor_dir,
                max_bars    = 120,
                max_date    = self._last_processed_date,  # exclude common[-1]
            )
            log.info("[%s] _init_chart_zscores: wrote %d historical z-score rows (up to %s).", self._sid, n_written, self._last_processed_date)
            write_zscore_json(self, self._monitor_dir, self._store)
            self._chart_renderer = make_chart_renderer(self, self._monitor_dir, self._store)
            log.info("[%s] Chart renderer wired.", self._sid)
        except Exception:
            log.exception("[%s] _init_chart_zscores failed — chart not initialised.", self._sid)

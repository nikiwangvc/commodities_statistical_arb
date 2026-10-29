# ── StatsArb live trading image ───────────────────────────────────────────────
# Ubuntu 22.04 / Python 3.11
# Handles both crypto (NautilusTrader / Hyperliquid) and futures (ib_insync/IB)
# branches.  The entry-point is always live_multi.py; the --type argument
# selects the branch.
FROM python:3.12-slim AS base

# System deps: tzdata for correct timestamp handling; libgomp for numpy BLAS
RUN apt-get update && apt-get install -y --no-install-recommends \
        tzdata \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

ENV TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# ── Python dependencies ───────────────────────────────────────────────────────
# requires-live.txt intentionally excludes backtesting-only packages
# (vectorbt, backtrader, matplotlib) which are not needed at runtime and
# cause build failures on slim images (vectorbt>=1.0 needs LLVM headers).
# nautilus_trader is installed here with [hyperliquid] extras to avoid a
# double-install conflict when it also appears in a plain requires.txt.
COPY requires-live.txt ./

RUN pip install --no-cache-dir -r requires-live.txt \
    && pip install --no-cache-dir \
        ib_insync==0.9.86 \
        "nautilus_trader[hyperliquid]>=1.225.0" \
        streamlit>=1.32

# ── application source ────────────────────────────────────────────────────────
COPY src/ ./src/

# Data and config are mounted at runtime (see docker-compose.yml).
# Create the expected directory structure so the app doesn't crash
# if the volume is empty on first start.
RUN mkdir -p \
        data/crypto/live \
        data/future/live \
        data/crypto/live/monitor \
        data/future/live/monitor \
        src/config

# ── default command (overridden per service in docker-compose.yml) ────────────
CMD ["python", "src/cli/live_multi.py", "--help"]

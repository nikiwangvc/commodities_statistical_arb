#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

echo "=== 1. UPDATE MARKET DATA ==="
python download_market_data.py

echo "=== 2. GENERATE SIGNALS ==="
python analyze_signals.py

echo "=== 3. RUN STRATEGY ENGINE ==="
python strategy_engine_v3.py

echo "=== 4. SAVE FORWARD SIGNAL ==="
python forward_v3.py

echo "=== 5. UPDATE PERSISTENT STATE ==="
python forward_state.py

echo "=== DAILY RUN COMPLETE ==="

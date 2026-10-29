#!/usr/bin/env python3
"""Check file sizes after refactoring."""

from pathlib import Path

def main():
    print("Files still exceeding 300 lines:")
    print("=" * 80)

    large_files = []
    for py_file in Path('src').rglob('*.py'):
        line_count = sum(1 for _ in open(py_file, 'r', encoding='utf-8'))
        if line_count > 300:
            rel_path = py_file.relative_to('src')
            large_files.append((rel_path, line_count))

    # Sort by line count (descending)
    large_files.sort(key=lambda x: x[1], reverse=True)

    for rel_path, line_count in large_files:
        print(f"{rel_path}: {line_count} lines")

    print(f"\nTotal: {len(large_files)} files over 300 lines")

    # Show breakdown by directory
    print("\n\nBreakdown by directory:")
    print("=" * 80)

    dir_stats = {}
    for rel_path, line_count in large_files:
        dir_name = str(rel_path).split('/')[0] if '/' in str(rel_path) else str(rel_path).split('\\')[0]
        dir_stats[dir_name] = dir_stats.get(dir_name, 0) + 1

    for dir_name, count in sorted(dir_stats.items()):
        print(f"{dir_name}: {count} files")

    # Recommendations
    print("\n\nRecommendations for splitting:")
    print("=" * 80)

    recommendations = [
        ("strategies/live/future/strategy.py (881 lines)", "Split into: lifecycle.py, execution.py, recovery.py, bar_handlers.py"),
        ("engine/backtest/engine.py (814 lines)", "Split into: runner.py, portfolio.py, engine_core.py"),
        ("strategies/live/crypto/strategy.py (759 lines)", "Split into: strategy_core.py, adapter_shim.py, execution.py"),
        ("strategies/base/strategy.py (612 lines)", "Split into: config.py, core.py, estimation.py, signals.py"),
        ("brokers/ib/adapter.py (616 lines)", "Split into: connection.py, orders.py, market_data.py"),
        ("storage/state_store.py (619 lines)", "Split into: state_store.py, signals.py, positions.py"),
    ]

    for file_desc, suggestion in recommendations:
        print(f"\n{file_desc}")
        print(f"  → {suggestion}")

if __name__ == '__main__':
    main()
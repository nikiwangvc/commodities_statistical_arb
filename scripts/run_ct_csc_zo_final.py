#!/usr/bin/env python3
"""One-command, self-contained CSC/ZO + CT/ZO research audit.
Run from repo root: python scripts/run_ct_csc_zo_final.py
"""
import subprocess,sys
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
source=repo/'research/ct_csc_zo_final/code/run_all.py'
if not source.exists():raise SystemExit(f'Missing: {source}; unzip upload package at repository root')
raise SystemExit(subprocess.call([sys.executable,str(source)],cwd=repo))

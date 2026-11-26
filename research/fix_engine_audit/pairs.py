"""Pairs of the April report that the team's data covers (11 of 14; TT and C have no data), with the dollar
value of one unit of the quoted price in the series built by build_series.py.
Point values are contract size times quote unit (general knowledge of the contract specifications, cross-read
with unit_of_measure_qty in the dataset; to confirm against the exchange rulebooks):
  CT 50,000 lb in cents      500      ZO, ZS, ZW 5,000 bu in cents   50      ZR 2,000 cwt in dollars  2,000
  CL 1,000 bbl               1,000    HO 42,000 gal                  42,000  GC 100 oz                100
  CB 20,000 lb in cents      200      CSC 20,000 lb in dollars       20,000  DA 2,000 cwt in dollars  2,000
  RS 20 tonnes (converted to US dollars in the series)               20
"""
POINT_VALUE = {'CT': 500.0, 'ZO': 50.0, 'ZS': 50.0, 'ZW': 50.0, 'ZR': 2000.0, 'CL': 1000.0, 'HO': 42000.0,
               'HO2': 42000.0, 'GC': 100.0, 'GC2': 100.0, 'CB': 200.0, 'CSC': 20000.0, 'DA': 2000.0, 'RS': 20.0}
# name: (leg A, leg B, calendar spread?)
PAIRS = {
    'HO_HO2': ('HO', 'HO2', True), 'GC_GC2': ('GC', 'GC2', True),
    'CL_HO': ('CL', 'HO', False), 'ZS_ZW': ('ZS', 'ZW', False), 'RS_ZW': ('RS', 'ZW', False),
    'CB_CSC': ('CB', 'CSC', False), 'CB_ZO': ('CB', 'ZO', False), 'CSC_ZO': ('CSC', 'ZO', False),
    'DA_ZO': ('DA', 'ZO', False), 'CT_ZO': ('CT', 'ZO', False), 'ZO_ZR': ('ZO', 'ZR', False),
}
EVAL_START, EVAL_END, WARMUP = '2023-11-20', '2026-04-10', 199
REPORT = {  # April report, section 3: total return and number of trades
    'ZS_ZW': (0.126, 4), 'GC_GC2': (0.182, 3), 'HO_HO2': (0.288, 6), 'CB_CSC': (0.021, 1), 'CSC_ZO': (0.056, 1),
    'CL_HO': (0.156, 2), 'CB_ZO': (0.054, 3), 'DA_ZO': (0.035, 1), 'RS_ZW': (0.026, 1), 'ZO_ZR': (0.046, 3),
    'CT_ZO': (0.032, 4)}


def staged_dates(series_dir, a, b):
    """Team protocol: 199 paired observations before the evaluation start, then the evaluation window."""
    import pandas as pd
    A = pd.read_csv(f'{series_dir}/{a}.csv', dtype={'date': str}).set_index('date')
    B = pd.read_csv(f'{series_dir}/{b}.csv', dtype={'date': str}).set_index('date')
    idx = sorted(A.index.intersection(B.index))
    hist = [d for d in idx if d < EVAL_START][-WARMUP:]
    ev = [d for d in idx if EVAL_START <= d <= EVAL_END]
    return A, B, hist + ev

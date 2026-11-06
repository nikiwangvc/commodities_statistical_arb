"""Confirm the revision changes entry block only and uses identical inputs."""
import argparse
import json
from pathlib import Path
import inspect
import pandas as pd
from .prepare import ROOT, sha
from .strategy import RSZWStrategy
from .entry_strategy import EntryOnlyStrategy
from .validate import validate


def main(root):
    checked=validate(root)
    baseline=Path(__file__).resolve().parent/'results'
    for p in (baseline/'inputs').iterdir():
        assert sha(p)==sha(root/'inputs'/p.name)
    original=(ROOT/'src/strategies/base/signals.py').read_text().split('    def _execute_signal(',1)[1]
    revised=inspect.getsource(EntryOnlyStrategy._execute_entry_revision).split('    def _execute_entry_revision(',1)[1]
    normalize = lambda text: '\n'.join(line.rstrip() for line in text.splitlines())
    assert normalize(original.split('        # 6. Crossover entry detection')[0]) == normalize(revised.split('        # 6. Entry-only revision')[0])
    assert normalize(original.split('        # 7. Size position')[1]) == normalize(revised.split('        # 7. Size position')[1])
    assert EntryOnlyStrategy._check_stop_loss_z is RSZWStrategy._check_stop_loss_z
    assert EntryOnlyStrategy._estimate is RSZWStrategy._estimate
    result={'identical_input_snapshots':True,'original_stop_method_inherited_unchanged':True,
        'original_estimation_method_inherited_unchanged':True,
        'all_non_entry_signal_blocks_identical_to_original':True,'scenarios':{}}
    for scenario in ('gold_cost_baseline','explicit_30bp_cost'):
        new=json.loads((root/scenario/'params_used.json').read_text())
        old=json.loads((baseline/scenario/'params_used.json').read_text())
        assert new==old
        audit=pd.read_csv(root/scenario/'native/entry_rule_audit.csv')
        prev=audit.previous_z_same_fit;cur=audit.current_z
        assert (cur.abs()>audit.entry_z).all()
        assert (cur.abs()<prev.abs()).all()
        assert (cur*prev>0).all()
        signals=pd.read_csv(root/scenario/'native/timing_signals.csv')
        entries=signals[signals.action.isin(['long_spread','short_spread'])]
        assert len(audit)==len(entries)
        stops=signals[signals.action.eq('stop_loss')]
        assert (stops.z.abs()>new['stop_loss_z']).all()
        result['scenarios'][scenario]={'entry_signals':len(audit),'stop_signals':len(stops),
            'all_entries_outside_two_and_reverting':True,'parameters_identical':True,
            'original_level_z_stop_verified':True,**checked[scenario]}
    (root/'entry_only_verification.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',type=Path)
    main(p.parse_args().output)

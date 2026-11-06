"""Portable entry point for the research folder whose display name contains spaces."""
import importlib.machinery
from pathlib import Path
import runpy
import sys
import types
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
PACKAGE = 'rszw_report_replication'
package = types.ModuleType(PACKAGE)
package.__path__ = [str(HERE)]
package.__package__ = PACKAGE
package.__spec__ = importlib.machinery.ModuleSpec(PACKAGE, loader=None, is_package=True)
sys.modules[PACKAGE] = package

if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print('Usage: python "research/RSZW Report Replication/run.py" {backtest|validate|validate-entry|test} [arguments]')
        raise SystemExit(0)
    mode, arguments = sys.argv[1], sys.argv[2:]
    if mode == 'test':
        suite = unittest.defaultTestLoader.loadTestsFromName(PACKAGE + '.test_report_rules')
        raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
    modules = {'backtest': '__main__', 'validate': 'validate', 'validate-entry': 'validate_entry_only'}
    if mode not in modules:
        raise SystemExit('Unknown mode: ' + mode)
    if mode == 'backtest' and '--config' not in arguments:
        arguments = ['--config', str(HERE / 'entry_config.json'), *arguments]
    sys.argv = [str(HERE / (modules[mode] + '.py')), *arguments]
    runpy.run_module(PACKAGE + '.' + modules[mode], run_name='__main__')

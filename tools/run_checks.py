"""Version-local unittest runner. Fixtures and logs stay within this root."""
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
(ROOT/'logs').mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT/'python'))
suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
with (ROOT/'logs/regression_final.log').open('w',encoding='utf-8') as log:
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
print(f'Tests: {result.testsRun}; failures: {len(result.failures)}; errors: {len(result.errors)}')
raise SystemExit(0 if result.wasSuccessful() else 1)

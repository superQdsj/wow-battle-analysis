"""Run the unit and research test suites and report skipped tests.

Data-dependent tests skip when the offline caches are absent, and unittest
still exits 0. ``--strict`` turns any skip into a failure for acceptance runs.

    python3 tools/run_tests.py [--strict]
"""
import argparse
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESEARCH_TESTS = ['research.phase20.test_phase20']


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--strict', action='store_true', help='fail when any test is skipped')
    parser.add_argument('-v', '--verbose', action='store_true')
    options = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    loader = unittest.TestLoader()
    # Same discovery as `python3 -m unittest discover -s tests`, plus research suites by module name.
    suite = unittest.TestSuite([loader.discover(str(ROOT/'tests')),
                                *(loader.loadTestsFromName(name) for name in RESEARCH_TESTS)])
    result = unittest.TextTestRunner(verbosity=2 if options.verbose else 1).run(suite)
    for test, reason in result.skipped:
        print(f'skipped: {test.id()}: {reason}')
    print(f'summary: {result.testsRun} run, {len(result.failures)} failed, {len(result.errors)} errors, '
          f'{len(result.skipped)} skipped')
    if result.skipped:
        print('WARNING: skipped tests did not run.' + ('' if options.strict else ' Use --strict for acceptance.'))
    ok = result.wasSuccessful() and not (options.strict and result.skipped)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

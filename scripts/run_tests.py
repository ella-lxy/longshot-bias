"""Run core pipeline tests; skip three archive-dependent checks by default."""
import argparse
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_TESTS = {
    'test_weather_final_protocol_v1.FinalProtocolTests.test_protocol_and_partitions_remain_frozen',
    'test_weather_final_protocol_v1.FinalProtocolTests.test_strategy_freeze_matches_development_artifacts',
    'test_weather_frozen_evaluation_v1.FrozenEvaluationTests.test_audit_precedes_evaluation_and_preserves_freeze',
}


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='Require all original archive data and freeze records')
    args = parser.parse_args()
    tests = list(flatten(unittest.defaultTestLoader.discover(str(ROOT / 'tests'))))
    if not args.full:
        for test in tests:
            if test.id() in ARCHIVE_TESTS:
                method = getattr(test.__class__, test._testMethodName)
                setattr(test.__class__, test._testMethodName,
                        unittest.skip('Requires original archived research inputs; use --full')(method))
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())

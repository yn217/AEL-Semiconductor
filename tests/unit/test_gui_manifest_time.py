import unittest

from sael.core.gui_acceptance_gate import coverage, validate_manifest


class ManifestTimeTest(unittest.TestCase):
    def test_coverage_uses_completion_time_not_input_order(self):
        obligation = dict(obligationId='O', specRevision='S')
        first = dict(runId='R1', commitSha='C', specRevision='S', fixtureDigest='F', environment='E',
                     browser='chromium', testVersion='1', seed=0, startedAt='2026-01-01T00:00:00Z',
                     finishedAt='2026-01-01T00:01:00Z', commands=['test'], obligationIds=['O'],
                     result='PASS', logDigest='a' * 64)
        second = dict(first, runId='R2', result='FAIL', failureReason='assertion',
                      finishedAt='2026-01-01T00:02:00Z')
        for runs in ([first, second], [second, first]):
            self.assertEqual(coverage([obligation], runs)['results']['O'], 'FAIL')
        tied = dict(second, finishedAt=first['finishedAt'])
        self.assertEqual(coverage([obligation], [first, tied])['results']['O'], 'UNKNOWN')

    def test_pass_requires_ordered_timezone_aware_times(self):
        run = dict(runId="R", commitSha="C", specRevision="S", fixtureDigest="F", environment="E",
                   browser="chromium", testVersion="1", seed=0, startedAt="2026-01-01T00:00:00Z",
                   finishedAt="2026-01-01T00:01:00Z", commands=["test"], obligationIds=["O"],
                   result="PASS", logDigest="a" * 64)
        self.assertEqual(validate_manifest(run), [])
        for finish in ("2025-12-31T23:59:59Z", "2026-01-01T00:01:00", "bad"):
            self.assertIn("invalid run time range", validate_manifest(dict(run, finishedAt=finish)))


if __name__ == "__main__":
    unittest.main()

import unittest

from sael.core.physical_consistency import SCOPE, POWER_CONTEXT, compare_measurement, power_reduction


class PhysicalConsistencyTest(unittest.TestCase):
    def test_scope_and_uncertainty(self):
        scope = {k: "same" for k in SCOPE}
        expected = dict(scope, metric="Fmax", operator="min", value=800, unit="MHz")
        observed = dict(scope, metric="Fmax", value="0.75", unit="GHz")
        result = compare_measurement(expected, observed)
        self.assertEqual((result["status"], float(result["margin"])), ("fail_candidate", -50))
        self.assertEqual(compare_measurement(expected, dict(observed, cornerRef="fast"))["status"], "incomparable")
        self.assertEqual(compare_measurement(expected, dict(observed, clockRef=None))["status"], "unknown")
        self.assertEqual(compare_measurement(expected, dict(observed, value="0.8", uncertainty="0.01"))["status"], "unknown")

    def test_digest_and_tool_version_mismatch_is_incomparable(self):
        scope = {k: "same" for k in SCOPE}
        expected = dict(scope, metric="Fmax", operator="min", value=800, unit="MHz")
        observed = dict(scope, metric="Fmax", value="0.8", unit="GHz")
        self.assertEqual(compare_measurement(expected, observed)["status"], "pass_scoped")
        for field in ("netlistDigest", "constraintDigest", "libraryDigest", "parasiticDigest", "toolVersion"):
            with self.subTest(field=field):
                self.assertEqual(compare_measurement(expected, dict(observed, **{field: "other"})),
                                 dict(status="incomparable", reasons=[field]))
                self.assertEqual(compare_measurement(expected, dict(observed, **{field: None})),
                                 dict(status="unknown", reasons=[field]))

    def test_power_digest_and_tool_version_mismatch_is_incomparable(self):
        scope = {k: "same" for k in POWER_CONTEXT}
        base = dict(scope, kind="dynamic", value=10, unit="mW")
        for field in ("netlistDigest", "constraintDigest", "libraryDigest", "parasiticDigest", "toolVersion"):
            with self.subTest(field=field):
                self.assertEqual(power_reduction(base, dict(base, **{field: "other"})),
                                 dict(status="incomparable", reasons=[field]))
                self.assertEqual(power_reduction(base, dict(base, **{field: ""}))["status"], "unknown")

    def test_power_requires_same_load_and_positive_baseline(self):
        scope = {k: "same" for k in POWER_CONTEXT}
        base = dict(scope, kind="dynamic", value=10, unit="mW")
        new = dict(base, value=6)
        self.assertEqual(float(power_reduction(base, new)["reduction"]), 0.4)
        self.assertEqual(power_reduction(base, dict(new, activityRef="other"))["status"], "incomparable")
        self.assertEqual(power_reduction(dict(base, value=0), new)["status"], "unknown")

    def test_power_reduction_propagates_measurement_bounds(self):
        scope = {k: "same" for k in POWER_CONTEXT}
        base = dict(scope, kind="dynamic", value=10, unit="mW", uncertainty=1)
        new = dict(base, value=6, uncertainty=1)
        result = power_reduction(base, new)
        low, high = map(float, result["reductionInterval"])
        self.assertAlmostEqual(low, 1 - 7 / 9)
        self.assertAlmostEqual(high, 1 - 5 / 11)
        self.assertEqual(power_reduction(dict(base, uncertainty=10), new)["status"], "unknown")

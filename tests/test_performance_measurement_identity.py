import unittest
from performance_scale import check_measurement_set


class MeasurementIdentityTests(unittest.TestCase):
    def test_missing_or_mixed_identity_is_not_comparable(self):
        a = dict(snapshotId="s1", profileId="p", cacheMode="warm")
        self.assertTrue(check_measurement_set([a, dict(a)])["ok"])
        for bad in ([], [{}], [a, dict(a, snapshotId="s2")], [a, dict(a, cacheMode="cold")]):
            self.assertFalse(check_measurement_set(bad)["ok"])

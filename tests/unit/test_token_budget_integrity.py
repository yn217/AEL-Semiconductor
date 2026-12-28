import unittest

from token_budget import build_manifest, validate_profile
from unit.test_token_budget import EST, PROFILE


class TokenBudgetIntegrityTest(unittest.TestCase):
    def test_invalid_estimates_cannot_create_capacity(self):
        for value in (-1, True, float("nan"), 1.5):
            with self.assertRaises(ValueError):
                build_manifest(PROFILE, "T", "CODE", dict(EST, system=value), 1000)

    def test_invalid_limits_and_corrections_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_profile(dict(PROFILE, contextLimit=True))
        for factor in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                build_manifest(PROFILE, "T", "CODE", EST, 1000,
                               correction=dict(approved=True, input=factor))

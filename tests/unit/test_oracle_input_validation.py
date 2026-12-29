"""Malformed oracle inputs must never become a PASS or raise in a runner."""
import unittest

from sael.ai import ai_quality_regression as oracle


class OracleInputValidation(unittest.TestCase):
    def test_invalid_shapes_across_fixtures(self):
        base = dict(fixtureId="sync_fifo", sourceDigest="digest", profileId="default",
                    initialState={"mode": "reset"}, events=[], assumptions=[], oracleVersion="v0.34")
        event = dict(domain="clk", edge=0, phase="sample", inputs={}, observedHandshake={})
        malformed = [None, [], {**base, "fixtureId": []}, {**base, "initialState": None},
                     {**base, "initialState": {"mode": "local", "queue": None}},
                     {**base, "assumptions": [{}]}, {**base, "events": None},
                     {**base, "events": [None]}, {**base, "events": [{**event, "inputs": []}]},
                     {**base, "events": [{**event, "observedHandshake": None}]},
                     {**base, "events": [{**event, "phase": "unknown"}]}]
        for value in malformed:
            with self.subTest(value=value):
                result = oracle.run_oracle(value)
                self.assertEqual(result[0]["reason"], "invalid_input")
                self.assertEqual(oracle.summarize(result)["overall"], "unknown")

    def test_valid_unknown_fixture_is_not_run(self):
        value = dict(fixtureId="future", sourceDigest="digest", profileId="default",
                     initialState={"mode": "reset"}, events=[], assumptions=[], oracleVersion="v0.34")
        self.assertEqual(oracle.run_oracle(value)[0]["status"], "not_run")

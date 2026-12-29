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

    def test_noc_invalid_stimuli_do_not_alias_or_create_credit(self):
        def run(inputs):
            event = dict(domain="clk", edge=0, phase="sample", inputs=inputs,
                         observedHandshake=dict(out_valid=False, pop=[], credit=[4, 4]))
            return oracle.run_oracle(dict(fixtureId="noc", sourceDigest="digest", profileId="default",
                                          initialState={"mode": "reset"}, events=[event],
                                          assumptions=[], oracleVersion="v0.34"))
        front = dict(input=0, vc=0, kind="single")
        for inputs in (dict(fronts=[front, front]), dict(fronts=[{**front, "vc": 2}]),
                       dict(returns=[-1, 0]), dict(returns=[1]), dict(returns=[2, 0])):
            with self.subTest(inputs=inputs):
                summary = oracle.summarize(run(inputs))
                self.assertEqual(summary["environmentViolations"], 1)
                self.assertNotEqual(summary["overall"], "pass")

    def test_fifo_initial_state_and_data_are_bounded(self):
        for fixture in ("sync_fifo", "async_fifo"):
            base = dict(fixtureId=fixture, sourceDigest="digest", profileId="default",
                        events=[], assumptions=[], oracleVersion="v0.34")
            for state in ({"mode": "reset", "queue": [1]}, {"mode": "local", "queue": [256]},
                          {"mode": "local", "queue": [None]}):
                with self.subTest(fixture=fixture, state=state):
                    result = oracle.run_oracle({**base, "initialState": state})
                    self.assertEqual(result[0]["reason"], "illegal_initial_state")
                    self.assertTrue(result[0]["environmentViolation"])
            event = dict(domain="wclk", edge=0, phase="sample", inputs={"wr_en": 1, "wr_data": None},
                         observedHandshake={})
            result = oracle.run_oracle({**base, "initialState": {"mode": "reset"}, "events": [event]})
            self.assertTrue(any(r["environmentViolation"] for r in result))

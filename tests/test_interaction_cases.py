from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interaction_cases import validate_interaction


class InteractionTest(unittest.TestCase):
    def setUp(self):
        self.ops = {"WRITE": {"phases": [dict(id="accept", domainRef="CLK")]},
                    "READ": {"phases": [dict(id="accept", domainRef="CLK")]}}
        self.case = dict(steps=[dict(id="S0", edge=0, domainRef="CLK"),
                                dict(id="S1", edge=1, domainRef="CLK")],
            occurrences=[dict(id="A", operationId="READ", phaseId="accept", stepRef="S0"),
                         dict(id="B", operationId="WRITE", phaseId="accept", stepRef="S1")],
            relations=[dict(kind="before", domainRef="CLK", **{"from": "A", "to": "B"},
                            minOffset=1, maxOffset=1)],
            resourceBindings=[dict(label=x) for x in ("a", "b", "c")],
            resourceRelations=[], expectations=[dict(stepRef="S1")])

    def test_read_then_write(self):
        self.assertFalse(validate_interaction(self.case, self.ops)["behaviorVerified"])

    def test_same_edge_and_domain_are_checked(self):
        case = deepcopy(self.case)
        case["relations"][0].update(kind="same_edge", minOffset=0, maxOffset=0)
        with self.assertRaises(ValueError):
            validate_interaction(case, self.ops)
        self.ops["WRITE"]["phases"][0]["domainRef"] = "OTHER"
        with self.assertRaises(ValueError):
            validate_interaction(self.case, self.ops)

    def test_resource_contradiction_is_transitive(self):
        self.case["resourceRelations"] = [
            dict(leftLabel="a", rightLabel="b", kind="same"),
            dict(leftLabel="b", rightLabel="c", kind="same"),
            dict(leftLabel="a", rightLabel="c", kind="distinct")]
        with self.assertRaises(ValueError):
            validate_interaction(self.case, self.ops)

"""EXT-127 candidate (#244): ordering and prefix are preserved in two-cycle interaction identities."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from combination_identity import interaction_canonical, identity_key


def load():
    cases = json.loads((ROOT / "tests/contracts/combination-identity-vectors.json").read_text("utf8"))["cases"]
    return next(c for c in cases if c["id"] == "VEC-IC-01")


def build(first, second, gap=1, prefix_wr="1"):
    """first/second: 'O-W' or 'O-R'; second occurs gap edges after first (0 = same edge)."""
    base = load()
    record = copy.deepcopy(base["record"])
    extra = copy.deepcopy(record["steps"][0])
    extra["id"], extra["edge"], extra["stimuli"] = "S1", gap, []
    record["steps"][0]["stimuli"][1]["value"]["value"] = prefix_wr
    if gap:
        record["steps"].append(extra)
    step_of = {first: "S0", second: "S1" if gap else "S0"}
    for occ in record["occurrences"]:
        occ["stepRef"] = step_of[occ["id"]]
    record["relations"] = [dict(record["relations"][0], **{"from": first, "to": second},
                                kind="before" if gap else "same_edge", minOffset=gap, maxOffset=gap)]
    record["expectations"] = []
    return interaction_canonical(record, base["operations"], base["resources"]), record, base


class MultiCycleIdentityTest(unittest.TestCase):
    def key(self, *args, **kw):
        return identity_key(build(*args, **kw)[0], interaction=True)

    def test_order_edge_and_prefix_get_distinct_ids(self):
        same_a, same_b = self.key("O-W", "O-R", gap=0), self.key("O-R", "O-W", gap=0)
        keys = {
            "A->B": self.key("O-W", "O-R"), "B->A": self.key("O-R", "O-W"), "same": same_a,
            "gap2": self.key("O-W", "O-R", gap=2),
            "prefix": self.key("O-W", "O-R", prefix_wr="0"),
        }
        self.assertTrue(all(keys.values()))
        self.assertEqual(len(set(keys.values())), len(keys))
        self.assertEqual(same_a, same_b)

    def test_identity_is_deterministic(self):
        self.assertEqual(self.key("O-W", "O-R"), self.key("O-W", "O-R"))

    def test_unsupported_shapes_get_no_key(self):
        _, record, base = build("O-W", "O-R")
        bad = copy.deepcopy(record)
        bad["relations"][0]["minOffset"] = bad["relations"][0]["maxOffset"] = 2
        self.assertIsNone(interaction_canonical(bad, base["operations"], base["resources"]))
        bad = copy.deepcopy(record)
        bad["steps"][1]["edge"] = 0
        self.assertIsNone(interaction_canonical(bad, base["operations"], base["resources"]))
        bad = copy.deepcopy(record)
        bad["occurrences"].append(dict(bad["occurrences"][0], id="O-X"))
        self.assertIsNone(interaction_canonical(bad, base["operations"], base["resources"]))


if __name__ == "__main__":
    unittest.main()

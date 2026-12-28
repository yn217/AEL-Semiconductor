import unittest

from requirement_atoms import check_group, valid_guard, validate_draft


class AtomGuardIntegrityTest(unittest.TestCase):
    def test_invalid_or_deep_guard_is_reported_without_crashing_group(self):
        guard = {"symbol": "ready"}
        for _ in range(70):
            guard = {"op": "not", "arg": guard}
        draft = dict(draftId="A", groupId="G", guard=guard)
        self.assertFalse(valid_guard(guard))
        self.assertIn("INVALID_GUARD_AST", {f["code"] for f in validate_draft(draft)})
        self.assertIn("INVALID_GUARD_AST", {f["code"] for f in check_group(dict(groupId="G", children=["A"]), [draft])})
        self.assertFalse(valid_guard({"op": "xor", "args": []}))

    def test_timing_distinguishes_obligations(self):
        base = dict(groupId="G", scope="fifo", trigger="read", effect="ack", guard={"symbol": "ready"})
        drafts = [dict(base, draftId="A", timing={"minCycles": 1}),
                  dict(base, draftId="B", timing={"minCycles": 2})]
        group = dict(groupId="G", children=["A", "B"])
        self.assertNotIn("DUPLICATE_OBLIGATION", {f["code"] for f in check_group(group, drafts)})
        drafts[1]["timing"] = {"minCycles": 1}
        self.assertIn("DUPLICATE_OBLIGATION", {f["code"] for f in check_group(group, drafts)})

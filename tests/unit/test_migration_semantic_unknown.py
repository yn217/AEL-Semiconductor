import unittest

from sael.core.schema_migration import Step, _semantic_changes


class MigrationSemanticUnknownTests(unittest.TestCase):
    def test_unavailable_semantics_requires_rereview(self):
        old = {"a": {"records": [{"id": "R", "value": 1},
                                   {"id": "A", "decision": "approved", "target": "R"}]}}
        new = {"a": {"records": [{"id": "R", "value": 2},
                                   {"id": "A", "decision": "approved", "target": "R"}]}}
        unknown = Step(1, 2, lambda r: r, semantic=lambda r: None)
        self.assertEqual(_semantic_changes(old, new, [unknown])[0]["reason"], "unknown")
        known = Step(1, 2, lambda r: r, semantic=lambda r: r.get("value"))
        self.assertEqual(_semantic_changes(old, new, [known])[0]["reason"], "changed")

import unittest

from ai_task_planner import resolve_boundaries


class PlannerBoundaryDepthTest(unittest.TestCase):
    def test_long_chain_and_cycle(self):
        rows = [dict(occurrenceId=str(i), continuesFrom=str(i + 1)) for i in range(3000)]
        rows.append(dict(occurrenceId="3000", elementType="PARAGRAPH"))
        self.assertTrue(all(r["groupId"] == "PARAGRAPH:3000" for r in resolve_boundaries(rows)))
        rows[-1]["continuesFrom"] = "0"
        self.assertTrue(all(r["groupId"] is None for r in resolve_boundaries(rows)))

    def test_duplicate_occurrence_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate occurrenceId"):
            resolve_boundaries([dict(occurrenceId="A"), dict(occurrenceId="A")])

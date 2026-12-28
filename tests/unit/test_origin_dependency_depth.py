import unittest

from requirement_origin import _reaches, stale_ids


class OriginDependencyDepthTest(unittest.TestCase):
    def test_deep_and_cyclic_dependencies_do_not_recurse(self):
        records = {str(i): dict(candidateId=str(i), premises=[str(i - 1)] if i else [],
                                scope=dict(revisionId="R", profile="P")) for i in range(3000)}
        records["0"]["scope"]["revisionId"] = "old"
        self.assertTrue(_reaches(records, "2999", "0"))
        self.assertEqual(len(stale_ids(records.values(), dict(revisionId="R", profile="P"))), 3000)
        records["0"]["premises"] = ["2999"]
        self.assertFalse(_reaches(records, "2999", "absent"))

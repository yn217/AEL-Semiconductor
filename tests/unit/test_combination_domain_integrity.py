import unittest

from condition_combination import exhaustive_chunk, int_range, pairwise, row_at


class CombinationDomainIntegrityTest(unittest.TestCase):
    def test_invalid_domains_cannot_silently_overwrite_rows(self):
        duplicate = [dict(id="a", type="bool"), dict(id="a", type="bool")]
        for generate in (lambda: exhaustive_chunk(duplicate), lambda: row_at(duplicate, 0),
                         lambda: pairwise(duplicate)):
            with self.assertRaises(ValueError):
                generate()
        with self.assertRaises(ValueError):
            exhaustive_chunk([dict(id="a", type="values", values=[])])
        with self.assertRaises(ValueError):
            int_range(10**9, False)

    def test_cursor_and_pair_budget_are_bounded(self):
        domains = [dict(id=str(i), type="bool") for i in range(10)]
        with self.assertRaises(ValueError):
            exhaustive_chunk(domains, cursor=-1)
        with self.assertRaises(ValueError):
            pairwise(domains, max_obligations=10)
        self.assertEqual(exhaustive_chunk(domains, cursor=1024)["rows"], [])

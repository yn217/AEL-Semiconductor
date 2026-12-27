import unittest

from test_dft_contract_model import MODE, CHAIN, MEM
from sael.core.dft_scoped_catalog import dft_catalog


def sources():
    def entry(rid, **kw):
        return dict(id=rid, snapshotId="SNAP1", profileId="P1", **kw)
    return dict(known_ids=[entry("CLK-1")], anchor_ids=[entry("ANC-1")], component_ids=[entry("CMP-TOP")],
                instances=[entry("I1", parentRef=None, pathSegments=["top"])], memory_ids=[entry("MEM-1")],
                algorithm_ids=[entry("ALG-1")], functional_operation_ids=[], element_ids=[entry("FF-1"), entry("FF-2")])


def check(records, catalogs=None):
    return dft_catalog(records, snapshot="SNAP1", profile="P1", catalogs=sources() if catalogs is None else catalogs)


class DftScopedCatalogTest(unittest.TestCase):
    def test_current_catalog_resolves_all_three_types(self):
        result = check([MODE, CHAIN, MEM])
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["undetermined"], [])
        self.assertFalse(result["approved"])

    def test_foreign_external_ids_and_ambiguous_modes_do_not_resolve(self):
        catalogs = sources()
        catalogs["element_ids"][0]["profileId"] = "P2"
        result = check([MODE, CHAIN], catalogs)
        self.assertEqual(result["records"], {})
        self.assertTrue(any(f.get("ref") == "FF-1" for f in result["findings"]))
        result = check([MODE, MODE, CHAIN])
        self.assertTrue(any(f["code"] == "UNRESOLVED_REF" and f["field"] == "modeRef" for f in result["findings"]))

    def test_missing_catalog_stays_unchecked_and_unknown_is_preserved(self):
        result = check([dict(MEM, repairPolicy={"status": "unknown"})], {})
        states = {(u["field"], u["status"]) for u in result["undetermined"]}
        self.assertIn(("repairPolicy", "unknown"), states)
        self.assertIn(("memoryRef", "unchecked"), states)


if __name__ == "__main__":
    unittest.main()

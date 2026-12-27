import unittest

from sael.core.transaction_ordering_catalog import transaction_ordering_catalog


def records():
    common = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="P", baseSnapshotId="S",
                  instancePath=["top", "ip"], sourceAnchorRefs=["ANC"])
    unknown = dict(state="unknown")
    rule = dict(common, id="RULE", kind="OrderingRule", scope="same-id", relation="in-order", exceptions=unknown)
    contract = dict(common, id="CONTRACT", kind="TransactionContract",
                    identityScope=dict(state="defined", description="same id", sourceAnchorRefs=["ANC"]),
                    requestEvent=dict(state="defined", ref="REQ"), acceptEvent=unknown, completionEvent=unknown,
                    responseEvent=dict(state="notApplicable", reason="no response"), orderingRules=["RULE"],
                    outstandingLimit=dict(state="defined", value="0"), retryRule=unknown,
                    abortRule=unknown, resetRule=unknown)
    instance = dict(common, id="TX", kind="TransactionInstance", contractRef="CONTRACT", transactionKey="3",
                    epoch="0", acceptSequence=unknown, events=[], status=unknown)
    return [rule, contract, instance]


def catalogs():
    scope = dict(snapshotId="S", profileId="P")
    return dict(anchors=[dict(scope, id="ANC")],
                instances=[dict(scope, id="IP", pathSegments=["top", "ip"])],
                events=[dict(scope, id="REQ", instancePath=["top", "ip"])])


def check(catalog):
    return transaction_ordering_catalog(records(), snapshot="S", profile="P", catalogs=catalog)


class TransactionOrderingCatalogTest(unittest.TestCase):
    def test_scoped_candidate_preserves_zero_unknown_and_not_applicable(self):
        result = check(catalogs())
        self.assertEqual(result["status"], "candidate")
        self.assertFalse(result["approved"])
        contract = result["records"]["CONTRACT"]
        self.assertEqual(contract["outstandingLimit"], dict(state="defined", value="0"))
        self.assertEqual(contract["retryRule"], dict(state="unknown"))
        self.assertEqual(contract["responseEvent"]["state"], "notApplicable")

    def test_foreign_and_wrong_instance_refs_are_not_resolved(self):
        data = catalogs()
        data["events"][0]["profileId"] = "other"
        self.assertIn("UNRESOLVED_EVENT", [f["code"] for f in check(data)["findings"]])
        data = catalogs()
        data["events"][0]["instancePath"] = ["top", "other"]
        self.assertEqual(check(data)["records"], {})
        data = catalogs()
        data["instances"][0]["snapshotId"] = "old"
        self.assertIn("UNRESOLVED_INSTANCE", [f["code"] for f in check(data)["findings"]])

    def test_missing_catalog_is_unknown_and_empty_is_not_unknown(self):
        data = catalogs()
        del data["anchors"]
        self.assertEqual(check(data)["status"], "unknown")
        data["anchors"] = []
        self.assertEqual(check(data)["status"], "invalid")

    def test_nested_anchor_and_duplicate_catalog_ids_are_checked(self):
        data = catalogs()
        data["anchors"].append(dict(data["anchors"][0]))
        self.assertIn("CATALOG_DUPLICATE_ID", [f["code"] for f in check(data)["findings"]])
        recs = records()
        recs[1]["identityScope"]["sourceAnchorRefs"] = ["MISSING"]
        result = transaction_ordering_catalog(recs, snapshot="S", profile="P", catalogs=catalogs())
        self.assertEqual(result["status"], "invalid")
        self.assertIn("unresolved source anchor", result["findings"][0]["message"])


if __name__ == "__main__":
    unittest.main()

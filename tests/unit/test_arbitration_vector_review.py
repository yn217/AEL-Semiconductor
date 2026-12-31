import unittest

from sael.analysis.arbitration_vector_review import review_vector_page


def page(**kw):
    return review_vector_page("S", "P", 2, [0, 1], table_id="T", size=4, **kw)


class ArbitrationVectorReviewTest(unittest.TestCase):
    def test_scoped_review_requires_matching_digest(self):
        scope = dict(instance_id="top.arb", requester_ids=["cpu", "dma"])
        initial = page(**scope)
        rid = initial["rows"][0]["id"]
        review = dict(state="explored", basis="REQ-1", snapshotId="S", profileId="P")
        self.assertEqual(page(**scope, reviews={rid: review})["rows"][0]["state"], "stale")
        review["scopeDigest"] = initial["scopeDigest"]
        self.assertEqual(page(**scope, reviews={rid: review})["rows"][0]["state"], "explored")

    def test_reviewed_exclusion_is_distinct_from_remaining_work(self):
        initial = page()
        ids = [r["id"] for r in initial["rows"]]
        reviews = {ids[0]: dict(state="not_applicable", basis="REQ-1", snapshotId="S", profileId="P"),
                   ids[1]: dict(state="explored", basis="", snapshotId="S", profileId="P"),
                   ids[2]: dict(state="explored", basis="old review", snapshotId="S", profileId="OLD")}
        result = page(reviews=reviews, mapping={ids[3]: ["OB-1"]},
                      obligations=[dict(id="OB-1", kind="VerificationObligation", profileId="P")])
        self.assertEqual([r["state"] for r in result["rows"]], ["not_applicable", "unknown", "stale", "unexplored"])
        self.assertEqual(set(result["registrations"]), set(ids[2:]))
        self.assertEqual(result["counts"]["not_applicable"], 1)
        self.assertEqual(result["obligationLinks"]["counts"]["mapped"], 1)
        self.assertFalse(result["verified"])
        self.assertEqual(result["nextOrdinal"], "4")

    def test_outside_page_and_unregistered_mapping_are_rejected(self):
        with self.assertRaises(ValueError):
            page(reviews={"other": dict(state="explored")})
        rid = page()["rows"][0]["id"]
        with self.assertRaises(ValueError):
            page(reviews={rid: dict(state="explored", basis="review", snapshotId="S", profileId="P")},
                 mapping={rid: ["OB-1"]})

    def test_other_profile_obligations_do_not_map(self):
        rid = page()["rows"][0]["id"]
        result = page(mapping={rid: ["OB-1"]},
                      obligations=[dict(id="OB-1", kind="VerificationObligation", profileId="OTHER")])
        self.assertEqual(result["obligationLinks"]["counts"]["mapped"], 0)


if __name__ == "__main__":
    unittest.main()

import unittest

from browse import BrowseIndex, IMPACT_PAGE


def anchor(key, artifact="ART-RTL", line=1, valid=True):
    return dict(id=key, kind="Anchor", artifact=artifact, valid=valid,
                snapshot=dict(span=dict(startLine=line, startColumn=1, endLine=line, endColumn=3)))


def trace(key, owner, aid, state="approved"):
    return dict(id=key, kind="Trace", **{"from": {"id": owner}}, to={"id": "ART-RTL"},
                relation="implemented_by", reviewState=state,
                anchors=[dict(anchorId=aid, role="implementation", order=0)])


class FollowAnchorTests(unittest.TestCase):
    def index(self, traces):
        return BrowseIndex([
            dict(id="REQ-A", kind="Requirement", sourceAnchors=[]),
            dict(id="REQ-B", kind="Requirement", parent="REQ-A", sourceAnchors=[]),
            dict(id="ART-RTL", kind="Artifact", artifactKind="rtl", path="rtl/a.sv"),
            anchor("ANC-A", line=20), anchor("ANC-B", line=2),
            anchor("ANC-BAD", valid=False), *traces,
        ])

    def test_rtl_link_states_include_stale_and_unresolved_outside_follow(self):
        rows = [trace("TR-A", "REQ-A", "ANC-A", "approved"),
                trace("TR-B", "REQ-A", "ANC-B", "proposed"),
                trace("TR-C", "REQ-A", "ANC-B", "stale"),
                trace("TR-D", "REQ-A", "ANC-BAD", "approved"),
                trace("TR-E", "REQ-A", "ANC-B", "rejected")]
        page = self.index(rows).impact_page("REQ-A")
        self.assertEqual(page["rtlLinkStates"], dict(approved=1, candidate=1, stale=1, unresolved=1, inactive=0))

    def test_candidates_and_invalid_anchors_do_not_follow(self):
        page = self.index([trace("TR-A", "REQ-A", "ANC-A", "draft"),
                           trace("TR-B", "REQ-A", "ANC-BAD")]).impact_page("REQ-A")
        self.assertIsNone(page["followAnchor"])
        self.assertGreater(page["activeCount"], 0)

    def test_proposed_preview_is_separate_and_deterministic(self):
        rows = [trace("TR-A", "REQ-A", "ANC-A", "proposed"),
                trace("TR-B", "REQ-B", "ANC-B", "proposed"),
                trace("TR-C", "REQ-A", "ANC-BAD", "proposed")]
        for ordered in (rows, list(reversed(rows))):
            page = self.index(ordered).impact_page("REQ-A")
            self.assertIsNone(page["followAnchor"])
            self.assertEqual(page["previewAnchor"]["id"], "ANC-A")
        page = self.index(rows + [trace("TR-D", "REQ-B", "ANC-B")]).impact_page("REQ-A")
        self.assertIsNone(page["followAnchor"])
        self.assertEqual(page["previewAnchor"]["id"], "ANC-A")

    def test_direct_approved_precedes_child_and_is_stable(self):
        rows = [trace("TR-B", "REQ-B", "ANC-B"), trace("TR-A", "REQ-A", "ANC-A")]
        for ordered in (rows, list(reversed(rows))):
            self.assertEqual(self.index(ordered).impact_page("REQ-A")["followAnchor"]["id"], "ANC-A")

    def test_multiple_ranges_keep_roles_and_represent_first_source_position(self):
        multi = trace("TR-M", "REQ-A", "ANC-A")
        multi["anchors"] = [dict(anchorId="ANC-A", role="state_update", order=0),
                            dict(anchorId="ANC-B", role="admission", order=1)]
        other = trace("TR-O", "REQ-A", "ANC-C")
        other["to"] = {"id": "ART-OTHER"}
        # Add a second artifact and anchor through the normal index construction.
        rows = [dict(id="REQ-A", kind="Requirement", sourceAnchors=[]),
                dict(id="ART-RTL", kind="Artifact", artifactKind="rtl", path="rtl/a.sv"),
                dict(id="ART-OTHER", kind="Artifact", artifactKind="rtl", path="rtl/b.sv"),
                anchor("ANC-A", line=20), anchor("ANC-B", line=2),
                anchor("ANC-C", artifact="ART-OTHER", line=7), multi, other]
        index = BrowseIndex(rows)
        page = index.impact_page("REQ-A")
        self.assertEqual(page["activeCount"], 3)
        self.assertEqual({a["artifact"]: a["id"] for a in page["active"]},
                         {"ART-RTL": "ANC-B", "ART-OTHER": "ANC-C"})
        for aid, role in (("ANC-A", "state_update"), ("ANC-B", "admission")):
            reason = index.impact_reason_page("REQ-A", aid)["items"][0]
            self.assertEqual(reason["ref"]["role"], role)
        spans = index.impact_ranges("REQ-A", "ART-RTL", 1, 30)
        self.assertEqual([a["id"] for a in spans], ["ANC-B", "ANC-A"])
        self.assertEqual(index.impact_ranges("REQ-A", "ART-RTL", 5, 10), [])

    def test_multi_file_ranges_step_across_page_boundary(self):
        rows = [dict(id="REQ-A", kind="Requirement", sourceAnchors=[]),
                dict(id="ART-RTL", kind="Artifact", artifactKind="rtl", path="a.sv"),
                dict(id="ART-OTHER", kind="Artifact", artifactKind="rtl", path="b.sv")]
        size = IMPACT_PAGE + 3
        refs = []
        for i in range(size):
            aid = f"ANC-{i}"
            rows.append(anchor(aid, line=2 * i + 1))
            refs.append(dict(anchorId=aid, role="state_update", order=i))
        first = trace("TR-M", "REQ-A", "ANC-0")
        first["anchors"] = refs
        second = trace("TR-O", "REQ-A", "ANC-OTHER")
        second["to"] = {"id": "ART-OTHER"}
        rows.extend([anchor("ANC-OTHER", artifact="ART-OTHER", line=4), first, second])
        index = BrowseIndex(rows)
        page = index.impact_page("REQ-A", include_ranges=False)
        self.assertEqual(page["targetCount"], size + 1)
        tail = index.impact_page("REQ-A", start=IMPACT_PAGE, include_ranges=False)
        self.assertEqual(len(tail["targets"]), 4)
        cursor = f"ANC-{IMPACT_PAGE - 1}"
        for expected in (f"ANC-{IMPACT_PAGE}", f"ANC-{IMPACT_PAGE + 1}",
                         f"ANC-{IMPACT_PAGE + 2}", "ANC-OTHER"):
            step = index.impact_step("REQ-A", 1, cursor)
            self.assertEqual((step["anchor"]["id"], step["offset"]), (expected, IMPACT_PAGE))
            self.assertEqual(index.impact_step("REQ-A", -1, expected)["anchor"]["id"], cursor)
            cursor = expected
        self.assertIsNone(index.impact_step("REQ-A", 1, cursor))

    def test_approved_child_is_available_without_automatic_follow(self):
        page = self.index([trace("TR-A", "REQ-A", "ANC-A", "draft"),
                           trace("TR-B", "REQ-B", "ANC-B")]).impact_page("REQ-A")
        self.assertIsNone(page["followAnchor"])
        self.assertEqual(page["indirect"], 1)
        self.assertTrue(any(t["anchor"]["id"] == "ANC-B" for t in page["targets"]))

    def test_rtl_approved_paint_excludes_candidates_but_keeps_shared_anchors(self):
        index = self.index([trace("TR-A", "REQ-A", "ANC-A"),
                            trace("TR-B", "REQ-A", "ANC-B", "draft"),
                            trace("TR-C", "REQ-B", "ANC-A", "draft")])
        all_ranges = index.impact_ranges("REQ-A", "ART-RTL", 1, 30)
        approved = index.impact_ranges("REQ-A", "ART-RTL", 1, 30, approved_only=True)
        self.assertEqual(len(all_ranges), 2)
        self.assertEqual([a["id"] for a in approved], ["ANC-A"])

    def test_stale_links_are_visible_but_never_followed_or_painted(self):
        index = self.index([trace("TR-S", "REQ-A", "ANC-A", "stale")])
        page = index.impact_page("REQ-A")
        self.assertEqual(page["activeCount"], 0)
        self.assertTrue(page["targets"][0]["anyStale"])
        self.assertFalse(page["targets"][0]["anyActive"])
        self.assertIsNone(page["followAnchor"])
        self.assertIsNone(page["previewAnchor"])
        self.assertIsNone(index.impact_step("REQ-A", 1))
        self.assertFalse(index.impact_has_anchor("REQ-A", "ANC-A"))
        for options in ({}, {"approved_only": True}, {"proposed_only": True}):
            self.assertEqual(index.impact_ranges("REQ-A", "ART-RTL", 1, 30, **options), [])

    def test_stale_and_approved_share_an_active_anchor(self):
        index = self.index([trace("TR-S", "REQ-A", "ANC-A", "stale"),
                            trace("TR-A", "REQ-A", "ANC-A")])
        page = index.impact_page("REQ-A")
        self.assertEqual(page["activeCount"], 1)
        self.assertTrue(page["targets"][0]["anyStale"])
        self.assertTrue(page["targets"][0]["anyActive"])
        self.assertTrue(index.impact_has_anchor("REQ-A", "ANC-A"))
        self.assertEqual(index.impact_step("REQ-A", 1)["anchor"]["id"], "ANC-A")

    def test_proposed_paint_uses_full_group_beyond_reference_preview_limit(self):
        rows = [trace(f"TR-{i}", "REQ-A", "ANC-A") for i in range(25)]
        rows += [trace("TR-P", "REQ-A", "ANC-A", "proposed"),
                 trace("TR-B", "REQ-A", "ANC-B")]
        index = self.index(rows)
        group = index.implementation("REQ-A")["_targetsByAnchor"]["ANC-A"]
        self.assertEqual(len(group["refs"]), 20)
        self.assertTrue(group["anyProposed"])
        ranges = index.impact_ranges("REQ-A", "ART-RTL", 1, 30, proposed_only=True)
        self.assertEqual([a["id"] for a in ranges], ["ANC-A"])

    def test_group_states_include_direct_and_child_beyond_preview_limit(self):
        rows = [trace(f"TR-{i}", "REQ-B", "ANC-A") for i in range(25)]
        rows.append(trace("TR-P", "REQ-A", "ANC-A", "proposed"))
        group = self.index(rows).implementation("REQ-A")["_targetsByAnchor"]["ANC-A"]
        self.assertEqual(len(group["refs"]), 20)
        self.assertTrue(all(group[key] for key in ("anyApproved", "anyProposed", "anyDirect", "anyIndirect")))
        self.assertFalse(group["allApproved"])

    def test_verification_follow_and_ranges_exclude_candidates(self):
        pattern = dict(id="VP-A", kind="VerificationPattern", title="Pattern",
                       profiles=["default"], lifecycle="draft", requirements=["REQ-A"])
        candidate = trace("TR-C", "VP-A", "ANC-C", "draft")
        approved = trace("TR-D", "VP-A", "ANC-D")
        candidate["relation"] = approved["relation"] = "observed_by"
        index = self.index([pattern, candidate, approved,
                            dict(id="ART-SVA", kind="Artifact", artifactKind="sva", path="a.sv"),
                            anchor("ANC-C", "ART-SVA", 2), anchor("ANC-D", "ART-SVA", 8)])
        page = index.verification_page("REQ-A", "sva")
        self.assertEqual(page["activeCount"], 2)
        self.assertEqual(page["followCount"], 1)
        self.assertEqual(page["followActive"][0]["id"], "ANC-D")
        ranges = index.impact_ranges("REQ-A", "ART-SVA", 1, 10, verification=True,
                                     artifact_kind="sva", approved_only=True)
        self.assertEqual([a["id"] for a in ranges], ["ANC-D"])


if __name__ == "__main__":
    unittest.main()

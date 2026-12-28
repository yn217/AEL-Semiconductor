"""Real InteractionCase links in the requirement-scoped generation projection."""
from types import SimpleNamespace

from ai_generation_view import page
from ai_verification_generation_model import split_leaf_targets


def test_interaction_expectations_join_only_explicit_obligations():
    req = dict(id="REQ", kind="Requirement", verificationScope="leaf",
               acceptance=[dict(id="AC")], sourceAnchors=["ANC"], statement="Requirement")
    ob = dict(id="OB", requirementId="REQ", acceptanceId="AC", profileId="P",
              viewpoint="BND", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["ANC"])
    case = dict(id="CASE", kind="InteractionCase", profileId="P", lifecycle="draft", expectations=[
        dict(id="E1", obligationRefs=["OB", "OTHER"],
             expectation=dict(kind="hold", sourceAnchorRefs=["ANC"])),
        dict(id="E2", obligationRefs=["OB"],
             expectation=dict(kind="undefined", reason="not specified", sourceAnchorRefs=["ANC"])),
        dict(id="E3", obligationRefs=["OB"],
             expectation=dict(kind="literal", sourceAnchorRefs=["MISSING"])),
        dict(id="E4", obligationRefs=[], expectation=dict(kind="hold", sourceAnchorRefs=["ANC"])),
    ])
    model = SimpleNamespace(profile="P", resolved={"ANC"}, records={"REQ": req, "ANC": dict(kind="Anchor", artifact="SPEC"),
                                                                    "SPEC": dict(kind="Artifact", artifactKind="spec")},
                            by_kind={"VerificationObligation": [ob], "InteractionCase": [
                                case, dict(case, id="OTHER-CASE", profileId="Q"),
                                dict(case, id="OLD", lifecycle="deprecated")]})
    data = page(model, "REQ")
    targets = {t["targetKey"]["expectationId"]: t["state"] for t in data["targets"]}
    assert targets == {None: "generatable", "E1": "generatable",
                       "E2": "spec_undecided", "E3": "insufficient_material"}
    assert data["proposals"] == [dict(caseId="CASE", expectationId="E4",
                                      obligationRef=None, task="obligation_proposal")]


def test_multi_obligation_and_broken_chain_do_not_create_spurious_proposals():
    req = dict(id="REQ", verificationScope="leaf", acceptance=[dict(id="AC")])
    ob = dict(id="OB", requirementId="REQ", acceptanceId="AC", profileId="P",
              viewpoint="FUNC", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["ANC"])
    broken = dict(ob, id="BROKEN", acceptanceId="MISSING")
    case = dict(id="CASE", profileId="P", expectations=[
        dict(id="E", obligationRefs=["OB", "BROKEN", "UNKNOWN"],
             expectation=dict(kind="hold", sourceAnchorRefs=["ANC"]))])
    result = split_leaf_targets([req], [ob, broken], [case], "P")
    assert [t["key"][:4] for t in result["targets"]] == [
        ("OB", "P", None, None), ("OB", "P", "CASE", "E")]
    assert result["unresolved"] == [dict(obligationId="BROKEN", code="acceptance_missing")]
    assert [p["obligationRef"] for p in result["proposals"]] == ["UNKNOWN"]

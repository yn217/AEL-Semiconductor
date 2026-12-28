"""docs/86 section 5 / 7.3 acceptance (AI-86-01..04, CTX-D01..D06).

Expected values come from the spec text, not from implementation output. Items whose
API does not exist yet FAIL (no skip/xfail). Hypothetical APIs expected in
ai_context_management: detect_scope_conflicts, check_resume, verify_evidence,
check_exact_span_claim, cache_lookup, check_review_manifest.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_context_management as acm
from ai_context_management import collect_context
from ai_provider_adapter import check_send, policy_from_dict
from provider_prompt import check_response

POLICY = {"id": "P", "allowedProviderIds": ["local1"], "allowedArtifactIds": ["ART-A"],
          "allowedClassification": ["public"], "allowExternal": True,
          "expiresAt": "2999-01-01T00:00:00Z", "approvalRef": "fixture-policy-review"}


def api(name):
    fn = getattr(acm, name, None)
    if fn is None:
        raise AssertionError("not implemented: ai_context_management." + name)
    return fn


def unit(uid, layer="terms", tokens=10, **kw):
    return dict({"unitId": uid, "artifactId": "ART-A", "span": [0, 1], "rawDigest": "d" + uid,
                 "sourceLayer": layer, "tokens": tokens}, **kw)


def ids(m):
    return [u["unitId"] for u in m["providedUnits"]]


def response(target="T1", artifact="ART-A", **extra):
    item = {"targetKey": target, "candidates": [{"text": "c"}],
            "evidenceRefs": [{"artifactId": artifact, "quote": "q"}],
            "unresolved": [], "limitations": []}
    item.update(extra)
    return json.dumps({"results": [item]})


class AI86_01(unittest.TestCase):
    def test_same_name_different_instance_distinguished(self):
        units = [unit("u1", scope="top.u_a.fifo"), unit("u2", scope="top.u_b.fifo")]
        detect = api("detect_scope_conflicts")
        self.assertEqual(detect(units, claimed_scope="top.u_a.fifo", name="fifo"), [])
        self.assertTrue(detect(units, claimed_scope=None, name="fifo"))

    def test_truncated_reference_recorded(self):
        def units():
            return [unit("a", "target_source", 10, required=True, refs=["b"]), unit("b", "references", 10)]
        ok = collect_context(["T"], units(), token_budget=100)["manifests"][0]
        self.assertEqual(ids(ok), ["a", "b"])
        self.assertEqual(ok["omittedUnits"], [])
        cut = collect_context(["T"], units(), token_budget=15)["manifests"][0]
        self.assertEqual([(o["unitId"], o["reason"]) for o in cut["omittedUnits"]], [("b", "budget")])

    def test_resume_version_mix_detected(self):
        chk = api("check_resume")
        same = {"snapshotId": "S1", "profileId": "P1"}
        self.assertEqual(chk(same, dict(same))["status"], "ok")
        self.assertNotEqual(chk(same, {"snapshotId": "S2", "profileId": "P1"})["status"], "ok")


class AI86_02(unittest.TestCase):
    def test_resume_keeps_all_targets(self):
        chk = api("check_resume")
        saved = {"snapshotId": "S1", "profileId": "P1", "targets": ["T1", "T2", "T3"], "done": ["T1"]}
        res = chk(saved, {"snapshotId": "S1", "profileId": "P1"})
        self.assertEqual(sorted(res["remaining"]), ["T2", "T3"])
        self.assertEqual(sorted(res["done"] + res["remaining"]), ["T1", "T2", "T3"])

    def test_resume_lost_target_detected(self):
        chk = api("check_resume")
        saved = {"snapshotId": "S1", "profileId": "P1", "targets": ["T1", "T2"], "done": ["T1"], "remaining": []}
        self.assertNotEqual(chk(saved, {"snapshotId": "S1", "profileId": "P1"})["status"], "ok")


class AI86_03(unittest.TestCase):
    def test_evidence_artifact_must_be_allowed(self):
        good = check_response(response(), ["T1"], ["ART-A"])
        self.assertEqual(good["status"], "success")
        bad = check_response(response(artifact="ART-X"), ["T1"], ["ART-A"])
        self.assertEqual(bad["committed"], [])
        self.assertEqual(bad["unprocessed"], ["T1"])

    def test_nonexistent_quote_and_version_mismatch_rejected(self):
        ver = api("verify_evidence")
        src = {"ART-A": {"text": "abc quote def", "digest": "h1"}}
        self.assertTrue(ver({"artifactId": "ART-A", "quote": "quote", "digest": "h1"}, src)["ok"])
        self.assertFalse(ver({"artifactId": "ART-A", "quote": "absent", "digest": "h1"}, src)["ok"])
        self.assertFalse(ver({"artifactId": "ART-A", "quote": "quote", "digest": "h0"}, src)["ok"])


class AI86_04(unittest.TestCase):
    def test_candidates_never_auto_approved(self):
        res = check_response(response(), ["T1"], ["ART-A"])
        self.assertIs(res["approved"], False)
        self.assertEqual(len(res["committed"]), 1)

    def test_self_approval_field_rejected(self):
        res = check_response(response(approved=True), ["T1"], ["ART-A"])
        self.assertIs(res["approved"], False)
        self.assertEqual(res["committed"], [])
        self.assertEqual(len(res["rejected"]), 1)


class CTX_D01(unittest.TestCase):
    def test_same_name_scopes_not_merged(self):
        detect = api("detect_scope_conflicts")
        units = [unit("u1", scope="top.a.cnt"), unit("u2", scope="top.b.cnt")]
        self.assertEqual(detect(units, claimed_scope="top.b.cnt", name="cnt"), [])
        self.assertTrue(detect(units, claimed_scope="top.c.cnt", name="cnt"))


class CTX_D02(unittest.TestCase):
    def test_split_when_separable_blocked_when_shared(self):
        sep = [unit("a", "target_source", 60, required=True, targetKey="X"),
               unit("b", "target_source", 60, required=True, targetKey="Y")]
        self.assertEqual(collect_context(["X", "Y"], sep, token_budget=120)["status"], "ready")
        self.assertEqual(collect_context(["X", "Y"], sep, token_budget=100)["status"], "split")
        shared = sep + [unit("r", "chapter_rules", 60, required=True)]
        self.assertEqual(collect_context(["X", "Y"], shared, token_budget=100)["status"], "blocked")
        part = [unit("a", "target_source", 60, required=True, targetKey="X"),
                unit("b", "target_source", 60, required=True, targetKey="Y"),
                unit("r", "chapter_rules", 30, required=True)]
        self.assertEqual(collect_context(["X", "Y"], part, token_budget=100)["status"], "split")

    def test_required_never_truncated(self):
        res = collect_context(["X"], [unit("a", "target_source", 150, required=True)], token_budget=100)
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["manifests"][0]["providedUnits"], [])


class CTX_D03(unittest.TestCase):
    def test_summary_cannot_claim_exact_span(self):
        chk = api("check_exact_span_claim")
        raw = {"unitId": "a", "representation": "raw", "span": [3, 9]}
        summ = {"unitId": "b", "representation": "summary", "span": [3, 9]}
        self.assertTrue(chk(raw)["ok"])
        self.assertFalse(chk(summ)["ok"])


class CTX_D04(unittest.TestCase):
    def test_denied_artifact_not_in_manifest(self):
        units = [unit("ok"), unit("no", artifactId="ART-DENY")]
        m = collect_context(["T"], units, token_budget=100, artifact_allowlist=["ART-A"])["manifests"][0]
        self.assertEqual(ids(m), ["ok"])
        self.assertEqual([(o["unitId"], o["reason"]) for o in m["omittedUnits"]], [("no", "denied")])

    def test_send_blocked_for_denied_artifact(self):
        policy = policy_from_dict(POLICY)
        prov = {"providerId": "local1", "locality": "local"}
        allow = check_send(policy, prov, [{"artifactId": "ART-A", "classification": "public"}])
        self.assertEqual(allow["status"], "allow")
        block = check_send(policy, prov, [{"artifactId": "ART-A", "classification": "public"},
                                          {"artifactId": "ART-DENY", "classification": "public"}])
        self.assertEqual(block["status"], "blocked")
        self.assertIn("artifact-not-allowed", block["reasons"])
        unapproved = policy_from_dict({k: v for k, v in POLICY.items() if k != "approvalRef"})
        self.assertIn("approval-unknown", check_send(unapproved, prov, [
            {"artifactId": "ART-A", "classification": "public"}])["reasons"])


class CTX_D05(unittest.TestCase):
    def test_stale_cache_rejected(self):
        look = api("cache_lookup")
        key = {"snapshotId": "S1", "profileId": "P1", "rawDigest": "h", "templateVersion": "t1"}
        cache = {json.dumps(key, sort_keys=True): "summary"}
        self.assertEqual(look(cache, key), "summary")
        self.assertIsNone(look(cache, dict(key, snapshotId="S2")))
        self.assertIsNone(look(cache, dict(key, rawDigest="h2")))
        self.assertIsNone(look(cache, dict(key, templateVersion="t2")))


class CTX_D06(unittest.TestCase):
    def test_review_manifest_leak_detected(self):
        chk = api("check_review_manifest")
        clean = {"providedUnits": [{"unitId": "a", "sourceLayer": "target_source"}]}
        self.assertEqual(chk(clean), [])
        leaky = dict(clean, generatorConclusion="ok", confidence=0.9, candidateText="x")
        self.assertTrue(chk(leaky))


if __name__ == "__main__":
    unittest.main()

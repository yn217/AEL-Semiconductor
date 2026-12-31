import tempfile
import unittest
import uuid
from pathlib import Path

from sael.review import spec_review_store as store


class SpecReviewStoreTest(unittest.TestCase):
    def test_mixed_resolved_and_missing_basis_cannot_be_approved(self):
        from types import SimpleNamespace
        from unittest import mock
        model = SimpleNamespace(snapshot_id="s1", profile="p1")
        ob = dict(expectedBasis=["anc-spec", "anc-missing"])
        payload = dict(snapshotId="s1", profileId="p1", targetId="REQ-1", targetDigest="d",
                       kind="source_quality", version=0, action="approve", reason="reviewed",
                       approvedScope=["source_quality"], key=str(uuid.uuid4()), confirmed=True)
        with (mock.patch.object(store, "obligation", return_value=ob),
              mock.patch.object(store, "anchor_basis", return_value=dict(approvable=True, unknownEvidence=["anc-missing"]))):
            with self.assertRaisesRegex(ValueError, "Resolved source basis required"):
                store.write(model, payload, "test")

    def test_approval_rejects_rtl_only_basis(self):
        from types import SimpleNamespace
        from unittest import mock
        span = dict(startLine=1, startColumn=1, endLine=1, endColumn=2)
        model = SimpleNamespace(
            root=Path(tempfile.gettempdir()), snapshot_id="s1", profile="p1",
            records={"anc-rtl": {"kind": "Anchor", "artifact": "art-rtl"},
                     "art-rtl": {"kind": "Artifact", "artifactKind": "rtl", "path": "a.sv"}},
            resolved={"anc-rtl"}, anchor_spans={"anc-rtl": span}, sources={})
        obligation = dict(id="ob1", targetId="REQ-1", targetDigest="d", reviewKind="source_quality",
                          expectedBasis=["anc-rtl"])
        payload = dict(snapshotId="s1", profileId="p1", targetId="REQ-1", targetDigest="d",
                       kind="source_quality", version=0, action="approve", reason="ok",
                       approvedScope=["source_quality"], key=str(uuid.uuid4()), confirmed=True)
        with mock.patch.object(store, "obligation", return_value=obligation):
            with self.assertRaisesRegex(ValueError, "Resolved source basis required"):
                store.write(model, payload, "test")

    def test_review_is_scoped_and_idempotent(self):
        from sael.source.model_loader import load
        model = load("examples/sync_fifo")
        with tempfile.TemporaryDirectory() as directory:
            model.root = Path(directory)
            page = store.page(model, "source_quality")
            obligation = page["items"][0]["obligation"]
            payload = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                targetId=obligation["targetId"], targetDigest=obligation["targetDigest"],
                kind=obligation["reviewKind"], version=0, action="hold", reason="Clarify source",
                approvedScope=None, key=str(uuid.uuid4()), confirmed=True)
            result = store.write(model, payload, "test")
            self.assertEqual(result["state"], "on_hold")
            self.assertEqual(store.receipt(model, payload, 'test'), dict(state='committed', decision=result))
            self.assertEqual(store.receipt(model, payload, 'other')['state'], 'conflict')
            self.assertEqual(store.receipt(model, dict(payload, reason='changed'), 'test')['state'], 'conflict')
            self.assertEqual(store.receipt(model, dict(payload, key=str(uuid.uuid4())), 'test')['state'], 'not-found')
            self.assertEqual(store.write(model, payload, "test"), result)
            with self.assertRaises(ValueError):
                store.write(model, dict(payload, key=str(uuid.uuid4())), "test")
            self.assertEqual(store.page(model, "source_quality")["items"][0]["obligation"]["version"], 1)

    def test_results_match_the_documented_spec_review_response(self):
        import json
        from jsonschema import Draft202012Validator, ValidationError
        from sael.source.model_loader import load
        api = json.loads((Path(__file__).resolve().parents[2] / "contracts/api/openapi.json").read_text(encoding="utf8"))
        schema = api["paths"]["/api/v1/spec-review"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        validator = Draft202012Validator(schema)
        model = load("examples/sync_fifo")
        with tempfile.TemporaryDirectory() as directory:
            model.root = Path(directory)
            page = store.page(model, "source_quality")
            validator.validate(page)
            obligation = page["items"][0]["obligation"]
            payload = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                targetId=obligation["targetId"], targetDigest=obligation["targetDigest"],
                kind=obligation["reviewKind"], version=0, action="hold", reason="Clarify source",
                approvedScope=None, key=str(uuid.uuid4()), confirmed=True)
            result = store.write(model, payload, "test")
            validator.validate(result)
            history = store.history(model, obligation["targetId"], obligation["reviewKind"], obligation["targetDigest"])
            validator.validate(history)
            with self.assertRaises(ValidationError):
                validator.validate({k: v for k, v in result.items() if k != "reviewer"})

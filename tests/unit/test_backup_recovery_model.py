"""#555: BackupManifest candidate (docs/98 8.1). Candidate contract; scopeDigest derivation is unspecified."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import backup_recovery_model as b

H = "a" * 64


def manifest():
    return {
        "backupId": "B1", "formatVersion": "0.1", "createdAt": "2026-12-22T00:00:00Z", "projectId": "P",
        "snapshotRefs": [{"kind": "snapshot", "ref": "S1", "dirty": False}],
        "schemaVersions": {"record": "1"},
        "files": [{"relativePath": "specs/a.md", "kind": "source", "byteLength": 3, "sha256": H, "required": True}],
        "excludedRefs": [{"ref": ".index/x.db", "reason": "derived-index"}],
        "scopeDigest": H,
    }


def codes(m):
    return [x["code"] for x in b.check_manifest(m)["findings"]]


class Backup(unittest.TestCase):
    def test_valid_is_full_and_digest_unverified(self):
        r = b.check_manifest(manifest())
        self.assertEqual((r["findings"], r["restorability"], r["scopeDigest"]), ([], "full", "unverified"))

    def test_schema_lists_same_fields_and_kinds(self):
        s = b.load_schema()
        self.assertEqual(tuple(s["required"]), b.TOP)
        self.assertEqual(set(s["properties"]["files"]["items"]["properties"]["kind"]["enum"]), b.KINDS)
        self.assertEqual(set(s["properties"]["files"]["items"]["properties"]), b.FILE_KEYS)

    def test_missing_and_unknown_fields(self):
        m = manifest(); del m["scopeDigest"]; m["extra"] = 1
        self.assertEqual(sorted(codes(m)), ["missing_field", "unknown_field"])
        self.assertEqual(b.check_manifest(m)["restorability"], "unknown")
        self.assertEqual(codes([]), ["not_object"])

    def test_file_validation(self):
        for patch, code in [({"kind": "index"}, "bad_kind"), ({"sha256": "XYZ"}, "bad_value"),
                            ({"byteLength": -1}, "bad_value"), ({"byteLength": True}, "bad_value"),
                            ({"relativePath": "../x"}, "unsafe_path"), ({"relativePath": "C:/x"}, "unsafe_path"),
                            ({"relativePath": "/x"}, "unsafe_path"), ({"relativePath": "a\\b"}, "unsafe_path"),
                            ({"required": "yes"}, "bad_value")]:
            m = manifest(); m["files"][0].update(patch)
            self.assertIn(code, codes(m), patch)
        m = manifest(); m["files"].append(dict(m["files"][0], relativePath="SPECS/A.md"))
        self.assertIn("duplicate_path", codes(m))

    def test_secrets_and_caches_not_included_by_default(self):
        for p in [".env", "cfg/provider-config.json", "keys/server.pem", "a/__pycache__/x.pyc", "credentials.json"]:
            m = manifest(); m["files"][0].update(relativePath=p, kind="config")
            self.assertIn("sensitive_file_included", codes(m), p)
        m = manifest(); m["excludedRefs"][0]["reason"] = "whatever"
        self.assertIn("bad_value", codes(m))

    def test_external_reference_only_is_distinguished(self):
        m = manifest(); m["files"].append(dict(m["files"][0], relativePath="ev/r.log", kind="evidence", bundled=False))
        r = b.check_manifest(m)
        self.assertEqual(r["restorability"], "reference_only")
        self.assertEqual([x["code"] for x in r["findings"]], ["originals_not_bundled"])
        m["files"][1]["required"] = False
        self.assertEqual(b.check_manifest(m)["restorability"], "full")

    def test_git_commit_alone_is_not_a_backup(self):
        m = manifest(); m["snapshotRefs"] = [{"kind": "git-commit", "ref": "abc", "dirty": True}]; m["files"] = []
        self.assertIn("git_commit_only", codes(m))
        self.assertEqual(b.check_manifest(m)["restorability"], "unknown")

    def test_dirty_state_must_be_explicit(self):
        m = manifest(); m["snapshotRefs"][0]["dirty"] = None
        self.assertIn("dirty_state_unspecified", codes(m))
        del m["snapshotRefs"][0]["dirty"]
        self.assertIn("dirty_state_unspecified", codes(m))

    def test_empty_refs_versions_and_bad_date(self):
        for k, v in [("snapshotRefs", []), ("schemaVersions", {}), ("createdAt", "yesterday"), ("scopeDigest", "abc")]:
            m = manifest(); m[k] = copy.deepcopy(v)
            self.assertIn("bad_value", codes(m), k)


if __name__ == "__main__":
    unittest.main()

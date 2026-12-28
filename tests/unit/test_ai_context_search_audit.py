import unittest

from sael.ai.ai_context_collection import (
    collect_searched_context, digest, inspect_manifest, search_context,
)


def unit(key, text, **overrides):
    return dict(dict(unitId=key, scopeKey="instance", artifactId="spec", category="reference",
                     snapshotId="s", profileId="p", representation="raw", sourceLayer="spec",
                     rawContent=text, rawDigest=digest(text.encode()), estimatedTokens=2), **overrides)


class ContextSearchAuditTests(unittest.TestCase):
    def test_search_filters_before_reading_and_records_truncation(self):
        units = [unit("B", "FIFO read"), unit("A", "fifo write"),
                 unit("C", "fifo", artifactId="secret"), unit("D", "fifo", snapshotId="old"),
                 unit("E", "fifo", generatorOnly=True), unit("F", "fifo", rawDigest="invalid")]
        result = search_context("FIFO", units, snapshot_id="s", profile_id="p",
                                artifact_scope=["spec", "secret"], allowlist=["spec"],
                                role="independent_review", limit=1)
        self.assertEqual(result["refs"], [["A", "instance"]])
        self.assertEqual(result["audit"]["candidateCount"], 2)
        self.assertEqual(result["audit"]["omittedByLimit"], 1)
        self.assertEqual(result["audit"]["excludedBeforeSearch"], {"denied": 2, "stale": 1, "digest": 1})

    def test_search_audit_is_pinned_and_truncated_work_is_partial(self):
        units = [unit("target", "target", category="target"), unit("A", "FIFO"), unit("B", "FIFO")]
        result = collect_searched_context(
            query="fifo", artifact_scope=["spec"], search_limit=1, task_id="t",
            snapshot_id="s", profile_id="p", targets=[["target", "instance"]],
            units=units, dependencies=[], allowlist=["spec"], token_budget=20, template_version="v1")
        self.assertEqual(result["status"], "partial")
        manifest = result["parent"]
        self.assertEqual(manifest["searchQueries"][0]["candidateCount"], 2)
        verdict = inspect_manifest(manifest, units, snapshot_id="s", profile_id="p",
                                   allowlist=["spec"], role="generation")
        self.assertEqual(verdict["status"], "ready")
        manifest["searchQueries"][0]["candidateCount"] = 1
        self.assertEqual(inspect_manifest(manifest, units, snapshot_id="s", profile_id="p",
                                          allowlist=["spec"], role="generation")["status"], "blocked")


if __name__ == "__main__":
    unittest.main()

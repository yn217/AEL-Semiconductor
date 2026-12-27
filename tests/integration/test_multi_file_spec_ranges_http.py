"""#56 / PRD-005: spec-side multiple ranges. One requirement whose source anchors span two spec files (several non-contiguous ranges
in each, one file beyond the 50-row page) must be browsable through source-files / source-locations over real HTTP."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server

REQ = "REQ-FIFO-001"
EXTRA = 120
ORIGINAL = ["ANC-SPEC-001", "ANC-SPEC-003-A", "ANC-SPEC-003-B"]


def create_project(destination):
    shutil.copytree(ROOT / "examples/sync_fifo", destination, ignore=shutil.ignore_patterns(".sael-cache"))
    lines = ["# extra spec"]
    for n in range(EXTRA):
        lines += [f"Rule {n:03d} holds.", ""]
    data = "\n".join(lines).encode()
    (destination / "specs/extra.md").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    base = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fixture")

    def write(folder, record):
        (destination / ".sael" / folder / (record["id"] + ".json")).write_text(json.dumps(record), "utf8")

    write("artifacts", dict(base, id="ART-SPEC-EXTRA", title="specs/extra.md", kind="Artifact", artifactKind="spec",
                            path="specs/extra.md", contentHash=digest, profiles=["default"]))
    ids = []
    for n in range(EXTRA):
        key = f"ANC-SPEC-EXTRA-{n:03d}"
        text = f"Rule {n:03d} holds."
        line = 2 + 2 * n
        write("anchors", dict(base, id=key, title=key, kind="Anchor", artifact="ART-SPEC-EXTRA", anchorKind="range",
                              locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
                              snapshot=dict(contentHash=digest, span=dict(startLine=line, startColumn=1,
                                                                         endLine=line, endColumn=1 + len(text)))))
        ids.append(key)
    path = destination / ".sael/requirements" / (REQ + ".json")
    record = json.loads(path.read_text("utf8"))
    record["sourceAnchors"] = ORIGINAL + ids[::-1]       # stored out of order: the API must sort by position
    path.write_text(json.dumps(record), "utf8")
    return ids


class MultiFileSpecRanges(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "p"
        self.extra = create_project(root)
        self.model = model_loader.load(root)

    def pages(self, get, artifact):
        items, start = [], 0
        while True:
            page = get("source-locations/" + REQ, artifact=artifact, start=start)
            if not page["items"]:
                return items, page["total"]
            self.assertEqual(page["offset"], start)
            items += page["items"]
            start += len(page["items"])

    def test_every_spec_range_of_both_files_is_listed_and_paged(self):
        with matrix_server(self.model) as get:
            files = get("source-files/" + REQ)
            self.assertEqual({(f["id"], f["count"]) for f in files["items"]},
                             {("ART-SPEC", len(ORIGINAL)), ("ART-SPEC-EXTRA", EXTRA)})
            self.assertEqual(files["total"], 2)

            extra, total = self.pages(get, "ART-SPEC-EXTRA")
            self.assertEqual((total, len(extra)), (EXTRA, EXTRA))
            self.assertEqual(len(get("source-locations/" + REQ, artifact="ART-SPEC-EXTRA")["items"]), 50)
            self.assertEqual([a["id"] for a in extra], self.extra)                         # sorted by line, each once
            self.assertTrue(all(a["valid"] and a["artifact"] == "ART-SPEC-EXTRA" for a in extra))
            lines = [a["snapshot"]["span"]["startLine"] for a in extra]
            self.assertEqual(lines, sorted(set(lines)))

            original, total = self.pages(get, "ART-SPEC")
            self.assertEqual(total, len(ORIGINAL))
            self.assertEqual({a["id"] for a in original}, set(ORIGINAL))
            self.assertTrue(all(a["artifact"] == "ART-SPEC" for a in original))
            starts = [a["snapshot"]["span"]["startLine"] for a in original]
            self.assertEqual(starts, sorted(starts))

            end = get("source-locations/" + REQ, artifact="ART-SPEC-EXTRA", start=EXTRA)
            self.assertEqual((end["items"], end["total"]), ([], EXTRA))

    def test_unrelated_artifact_is_empty_and_bad_queries_are_rejected(self):
        with matrix_server(self.model) as get:
            self.assertEqual(get("source-locations/" + REQ, artifact="ART-RTL")["total"], 0)
            for route, query, code in (("source-locations/NO-SUCH-REQ", dict(artifact="ART-SPEC"), 404),
                                       ("source-locations/" + REQ, dict(artifact="art-spec"), 400),
                                       ("source-locations/" + REQ, dict(artifact="ART-SPEC", start=-1), 400),
                                       ("source-locations/" + REQ, dict(artifact="ART-SPEC", start="x"), 400)):
                with self.subTest(route=route, query=query), self.assertRaises(HTTPError) as caught:
                    get(route, **query)
                self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()

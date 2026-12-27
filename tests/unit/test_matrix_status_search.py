"""PRD-013: status words work in matrix search as well as in state filters."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from integration.test_matrix_mixed_states_http import build, FAIL_OB, NA_OB, NOTRUN_OB
from matrix_index import MatrixIndex
import model_loader
from serve import display_records

NODE = """
const input = []
for await (const chunk of process.stdin) input.push(chunk)
const {records, profile, terms} = JSON.parse(Buffer.concat(input).toString('utf8'))
const {matrixQuery} = await import(process.argv[1])
const query = matrixQuery(records, profile)
const result = terms.map(term => query({term, start: 0, size: 1000, ticket: 1}).items
  .map(row => [row.req.id, row.ac.id, row.ob?.id || null]))
console.log(JSON.stringify(result))
"""


class MatrixStatusSearch(unittest.TestCase):
    def test_status_search_finds_all_matching_flags_on_real_mixed_project(self):
        terms = ["RTL 不足", "未実施", "FAIL 記録", "対象外・承認済み", "証跡不足"]
        with tempfile.TemporaryDirectory() as directory:
            model = model_loader.load(build(directory))
            records = list(display_records(model))
            index = MatrixIndex(records, model.profile)
            identity = lambda row: (row["req"]["id"], row["ac"]["id"], row["ob"]["id"] if row["ob"] else None)
            results = []
            for term in terms:
                selected = index.page(flag=term, term=term, size=100)
                expected = index.page(flag=term, size=100)
                self.assertGreater(expected["total"], 0, ascii(term))
                self.assertEqual(selected["total"], expected["total"], term)
                page = index.page(term=term, size=100)
                results.append([identity(row) for row in page["items"]])
            for term, ob in zip(terms[1:4], (NOTRUN_OB, FAIL_OB, NA_OB)):
                page = index.page(term=term, size=100)
                self.assertIn(ob, {row["ob"]["id"] for row in page["items"] if row["ob"]})
            if shutil.which("node"):
                module = (ROOT / "viewer/features/trace-graph/matrix-data.js").as_uri()
                done = subprocess.run(["node", "--input-type=module", "-e", NODE, module],
                    input=json.dumps(dict(records=records, profile=model.profile, terms=[t.lower() for t in terms])),
                    text=True, encoding="utf-8", capture_output=True, check=True, timeout=60)
                self.assertEqual(json.loads(done.stdout), json.loads(json.dumps(results)))


if __name__ == "__main__":
    unittest.main()

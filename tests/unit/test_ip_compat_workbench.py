import json
import unittest
from types import SimpleNamespace

from sael.core.ip_compat import release_digest
from sael.server.api_read import View


class CompatibilityWorkbenchTest(unittest.TestCase):
    def test_versioned_record_and_immutable_conflict(self):
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="p", diagnostics=[])
        view.snapshot = "s"
        view.key = b"test"
        old = dict(ipId="fifo", releaseId="A", ports=[], parameters=[], domains=[])
        new = dict(old, releaseId="B", parameters=[dict(name="DEPTH", type="int", default=8)])
        query = dict(profile="p", snapshot="s", records=json.dumps(dict(old=old, new=new)))
        status, result = view.get("/api/v1/ip-compatibility", query)
        self.assertEqual(status, 200)
        record = result["data"]
        self.assertEqual(record["reportDigest"], release_digest(record["report"]))
        self.assertEqual(record["reviewStatus"], "pending")
        self.assertFalse(record["report"]["autoReplace"])
        new["releaseId"] = "A"
        query["records"] = json.dumps(dict(old=old, new=new))
        self.assertEqual(view.get("/api/v1/ip-compatibility", query)[1]["data"]["report"]["status"],
                         "incompatible_candidate")
        self.assertEqual(view.get("/api/v1/ip-compatibility", dict(query, snapshot="old"))[0], 409)

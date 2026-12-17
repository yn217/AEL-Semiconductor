"""Exercise the actual stdio handshake and bounded read-only tools."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class McpTests(unittest.TestCase):
    def test_stdio(self):
        def request(i, method, params=None):
            return dict(jsonrpc="2.0", id=i, method=method, params=params or {})

        messages = [
            request(1, "initialize", {"protocolVersion": "2025-06-18"}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request(2, "tools/list"),
            request(3, "tools/call", {"name": "project_info"}),
            request(4, "tools/call", {"name": "read_source", "arguments":
                {"artifactId": "ART-RTL", "first": 1, "count": 2}}),
            request(5, "tools/call", {"name": "read_source", "arguments":
                {"artifactId": "../../secret", "first": 1, "count": 999999}}),
            request(6, "tools/call", {"name": "get_record", "arguments": {"id": "REQ-FIFO-003"}}),
            request(7, "tools/call", {"name": "list_links", "arguments":
                {"id": "REQ-FIFO-003", "limit": 1}}),
            request(8, "unknown"),
            request(9, "tools/call", {"name": "find_records", "arguments":
                {"prefix": "req-fifo-", "limit": 1}}),
        ]
        proc = subprocess.run([sys.executable, "sael_mcp.py", "--project", "examples/sync_fifo"],
            cwd=ROOT, input="".join(json.dumps(m) + "\n" for m in messages),
            text=True, capture_output=True, timeout=30, check=True)
        replies = {r["id"]: r for r in map(json.loads, proc.stdout.splitlines())}
        self.assertEqual(len(replies), 9)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(replies[2]["result"]["tools"]), 5)
        self.assertTrue(replies[5]["result"]["isError"])
        for i in (3, 4, 6, 7):
            self.assertFalse(replies[i]["result"].get("isError"), f"request {i}")
            result = json.loads(replies[i]["result"]["content"][0]["text"])
            self.assertTrue(result["snapshotId"])
        self.assertEqual(replies[8]["error"]["code"], -32601)
        found = json.loads(replies[9]["result"]["content"][0]["text"])["data"]
        self.assertEqual(len(found["records"]), 1)
        self.assertGreater(found["total"], 1)
        self.assertEqual(found["nextOffset"], 1)


if __name__ == "__main__":
    unittest.main()

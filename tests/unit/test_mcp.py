"""Exercise the actual stdio handshake and bounded read-only tools."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class McpTests(unittest.TestCase):
    def test_project_info_advertises_read_only_selection_capabilities(self):
        from sael.source import model_loader
        from sael.integration.mcp import Server
        manifest = Server(model_loader.load(ROOT / 'examples/sync_fifo')).call('project_info', {})['capabilityManifest']
        self.assertEqual(manifest['selectionKinds'], ['diagram_element'])
        self.assertEqual(manifest['writeCapabilities'], [])

    def test_diagram_selection_resolves_only_current_registered_element(self):
        from sael.source import model_loader
        from sael.source import diagram
        from sael.integration.mcp import Server
        model = model_loader.load(ROOT / 'examples/sync_fifo')
        server = Server(model)
        aid = 'ART-FIFO-DIAGRAM'
        args = dict(messageId='m1', correlationToken='t1', snapshotId=model.snapshot_id,
                    profileId=model.profile, selectionKind='diagram_element',
                    artifactRef=dict(artifactId=aid, revisionDigest=model.sources[aid].hash),
                    selectionPayload=diagram.target(model, aid, 'write_gate'))
        result = server.call('verify_selection', args)
        self.assertEqual(result['state'], 'resolved')
        self.assertEqual(result['selection']['target']['elementId'], 'write_gate')
        self.assertEqual((result['correlationToken'], result['cause']), ('t1', 'programmatic'))
        self.assertEqual(server.call('verify_selection', args)['state'], 'ignored')
        unpinned = dict(args, correlationToken='unpinned',
                        selectionPayload=dict(viewId='fifo-functional', elementId='write_gate'))
        self.assertEqual(server.call('verify_selection', unpinned)['state'], 'unsupported')
        self.assertEqual(server.call('verify_selection', unpinned)['state'], 'ignored')
        old_target = dict(args, correlationToken='old-target',
                          selectionPayload=dict(args['selectionPayload'], revision=0))
        self.assertEqual(server.call('verify_selection', old_target)['state'], 'stale')
        self.assertEqual(server.call('verify_selection', dict(args, cause=result['cause']))['state'], 'ignored')
        stale = dict(args, correlationToken='t2', artifactRef=dict(args['artifactRef'], revisionDigest='old'))
        self.assertEqual(server.call('verify_selection', stale)['state'], 'stale')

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
        proc = subprocess.run([sys.executable, "tools/launchers/sael_mcp.py", "--project", "examples/sync_fifo"],
            cwd=ROOT, input="".join(json.dumps(m) + "\n" for m in messages),
            text=True, capture_output=True, timeout=30, check=True)
        replies = {r["id"]: r for r in map(json.loads, proc.stdout.splitlines())}
        self.assertEqual(len(replies), 9)
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({tool["name"] for tool in replies[2]["result"]["tools"]},
                         {"project_info", "find_records", "get_record", "list_links", "read_source",
                          "verify_selection", "reference_scoreboard_view"})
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

    def test_verify_selection(self):
        def call(i, args):
            return dict(jsonrpc="2.0", id=i, method="tools/call",
                        params=dict(name="verify_selection", arguments=args))
        info = [call(0, {})]
        info[0]["params"] = dict(name="project_info")
        src = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(
            name="read_source", arguments=dict(artifactId="ART-RTL", first=1, count=1)))
        def run(msgs):
            proc = subprocess.run([sys.executable, "tools/launchers/sael_mcp.py", "--project", "examples/sync_fifo"],
                cwd=ROOT, input="".join(json.dumps(m) + "\n" for m in msgs), text=True,
                capture_output=True, timeout=30, check=True)
            return [json.loads(r) for r in proc.stdout.splitlines()]
        first = run([info[0], src])
        snap = json.loads(first[0]["result"]["content"][0]["text"])["data"]
        digest = json.loads(first[1]["result"]["content"][0]["text"])["data"]["hash"]

        def msg(i, **kw):
            a = dict(messageId=f"m{i}", correlationToken=f"t{i}", snapshotId=snap["snapshotId"],
                     profileId=snap["profileId"], selectionKind="signal_slice",
                     artifactRef=dict(artifactId="ART-RTL", revisionDigest=digest))
            a.update(kw)
            return call(i, a)
        msgs = [msg(1), msg(2, snapshotId="old"), msg(3, selectionKind="bogus"),
                msg(4, artifactRef=dict(artifactId="ART-RTL", revisionDigest="0")),
                msg(5, artifactRef=dict(artifactId="NOPE", revisionDigest=digest)),
                msg(6, correlationToken="t1"), msg(7, profileId="other")]
        out = {r["id"]: json.loads(r["result"]["content"][0]["text"])["data"] for r in run(msgs)}
        self.assertEqual([out[i]["state"] for i in range(1, 8)],
                         ["unsupported", "stale", "unsupported", "stale", "missing", "ignored", "stale"])
        loop = {r["id"]: json.loads(r["result"]["content"][0]["text"])["data"] for r in run(
            [msg(11, snapshotId="old", correlationToken="x"), msg(12, correlationToken="x"),
             msg(13, correlationToken="x", snapshotId="old")])}
        self.assertEqual([loop[i]["state"] for i in (11, 12, 13)], ["stale", "ignored", "stale"])
        self.assertFalse(any(loop[i]["versionVerified"] for i in (11, 12, 13)))
        echo = {r["id"]: json.loads(r["result"]["content"][0]["text"])["data"] for r in run(
            [msg(21, correlationToken="e", selectionKind="bogus"),
             msg(22, correlationToken="e", selectionKind="bogus"),
             msg(23, correlationToken="e", artifactRef=dict(artifactId="NOPE", revisionDigest="0")),
             msg(24, correlationToken="e2"), msg(25, correlationToken="e2", messageId="other")])}
        self.assertEqual([echo[i]["state"] for i in range(21, 26)],
                         ["unsupported", "ignored", "ignored", "unsupported", "ignored"])
        self.assertFalse(any(echo[i]["versionVerified"] for i in (22, 23, 25)))
        self.assertTrue(out[1]["versionVerified"])
        self.assertFalse(any(out[i]["versionVerified"] for i in range(2, 8)))

    def test_no_resolution_without_approved_mapping(self):
        boot = run_session([tool(1, "project_info"),
                            tool(2, "read_source", artifactId="ART-RTL", first=1, count=1)])
        snap, digest = payload(boot[1]), payload(boot[2])["hash"]
        kinds = ["instance", "port", "net", "signal_slice", "time_range", "diagram_element"]
        replies = run_session([tool(10 + i, "verify_selection", messageId=f"m{i}",
                                    correlationToken=f"k{i}", snapshotId=snap["snapshotId"],
                                    profileId=snap["profileId"], selectionKind=kind,
                                    artifactRef=dict(artifactId="ART-RTL", revisionDigest=digest))
                               for i, kind in enumerate(kinds)])
        results = [payload(replies[10 + i]) for i in range(len(kinds))]
        self.assertEqual({r["state"] for r in results}, {"unsupported"})
        self.assertTrue(all(r["versionVerified"] for r in results))
        for r in results:
            self.assertEqual(set(r), {"messageId", "correlationToken", "cause", "state", "reason", "versionVerified"})

    def test_contract_fields_accepted_and_artifact_profile_checked(self):
        boot = run_session([tool(1, "project_info"),
                            tool(2, "read_source", artifactId="ART-RTL", first=1, count=1)])
        snap, digest = payload(boot[1]), payload(boot[2])["hash"]
        contract = dict(messageId="c1", correlationToken="k1", originClientId="viewer-1", originPaneId="pane-a",
                        snapshotId=snap["snapshotId"], profileId=snap["profileId"], selectionKind="signal_slice",
                        selectionPayload=dict(signal="clk", unit="ns", start=0, end=4), cause="user",
                        artifactRef=dict(artifactId="ART-RTL", revisionDigest=digest, toolId="sim",
                                         profileId=snap["profileId"], kind="source"))
        replies = run_session([
            tool(10, "verify_selection", **contract),
            tool(11, "verify_selection", **dict(contract, messageId="c2", correlationToken="k2",
                 artifactRef=dict(contract["artifactRef"], profileId="other"))),
            tool(12, "verify_selection", **dict(contract, messageId="c3", correlationToken="k3", originClientId=[])),
        ])
        self.assertEqual(payload(replies[10])["state"], "unsupported")
        self.assertTrue(payload(replies[10])["versionVerified"])
        self.assertEqual(payload(replies[11])["state"], "stale")
        self.assertFalse(payload(replies[11])["versionVerified"])
        self.assertTrue(replies[12]["result"]["isError"])

    def test_rejected_selection_keeps_local_reads(self):
        replies = run_session([
            tool(1, "verify_selection", messageId="a", correlationToken="s", snapshotId="old",
                 profileId="other", selectionKind="instance",
                 artifactRef=dict(artifactId="ART-RTL", revisionDigest="0")),
            tool(2, "get_record", id="REQ-FIFO-003")])
        self.assertEqual(payload(replies[1])["state"], "stale")
        self.assertFalse(replies[2]["result"].get("isError"))
        self.assertEqual(payload(replies[2])["id"], "REQ-FIFO-003")

    def test_programmatic_echo_does_not_consume_user_token(self):
        boot = run_session([tool(1, "project_info"),
                            tool(2, "read_source", artifactId="ART-RTL", first=1, count=1)])
        snap, digest = payload(boot[1]), payload(boot[2])["hash"]
        selection = dict(messageId="echo", correlationToken="cycle", snapshotId=snap["snapshotId"],
                         profileId=snap["profileId"], selectionKind="signal_slice",
                         artifactRef=dict(artifactId="ART-RTL", revisionDigest=digest))
        replies = run_session([
            tool(10, "verify_selection", **dict(selection, cause="programmatic")),
            tool(11, "verify_selection", **dict(selection, messageId="user", cause="user")),
            tool(12, "verify_selection", **dict(selection, messageId="reflection", cause="user")),
            tool(13, "verify_selection", **dict(selection, correlationToken="unknown", cause="unknown")),
            tool(14, "get_record", id="REQ-FIFO-003"),
        ])
        self.assertEqual([payload(replies[i])["state"] for i in range(10, 14)],
                         ["ignored", "unsupported", "ignored", "unsupported"])
        self.assertTrue(payload(replies[11])["versionVerified"])
        self.assertEqual(payload(replies[14])["id"], "REQ-FIFO-003")


def run_session(msgs):
    proc = subprocess.run([sys.executable, "tools/launchers/sael_mcp.py", "--project", "examples/sync_fifo"],
                          cwd=ROOT, input="".join(json.dumps(m) + "\n" for m in msgs), text=True,
                          capture_output=True, timeout=30, check=True)
    return {r["id"]: r for r in map(json.loads, proc.stdout.splitlines())}


def tool(i, name, **arguments):
    return dict(jsonrpc="2.0", id=i, method="tools/call", params=dict(name=name, arguments=arguments))


def payload(reply):
    return json.loads(reply["result"]["content"][0]["text"])["data"]


if __name__ == "__main__":
    unittest.main()

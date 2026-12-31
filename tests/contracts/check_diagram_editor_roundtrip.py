"""Diagram Harness/Editor round-trip contract candidate (REM-046, AT-028).

Candidate only: not an adopted protocol. A fixed, read-only mock editor stands in
for the external Diagram Harness/Editor. The checker drives the real Workbench
entry point (`sael.py serve` -> /api/v1/diagram/<snapshot>/<artifact>) on an
isolated copy of examples/sync_fifo, builds versioned targets
(diagramId + viewId + elementId + revision + contentHash) and round-trips them
through the mock. Nothing writes to or redraws the diagram; external
interoperability with a real editor is not measured here.

Run: python tests/contracts/check_diagram_editor_roundtrip.py
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = "ART-FIFO-DIAGRAM"
SVG_NS = "{http://www.w3.org/2000/svg}"


class FixedMockEditor:
    """Read-only stand-in for an external editor holding one diagram revision.

    It exposes the selection API named in docs/17 section 2 and never writes,
    re-lays out or redraws the drawing it was given.
    """

    def __init__(self, diagram_id, view_id, revision, content_hash, svg):
        self.diagram_id, self.view_id = diagram_id, view_id
        self.revision, self.content_hash = revision, content_hash
        self._svg = svg
        self._digest = hashlib.sha256(svg.encode("utf-8")).hexdigest()
        root = ET.fromstring(svg)
        self._elements = {node.get("id"): node.tag.replace(SVG_NS, "") for node in root.iter() if node.get("id")}
        self._selection = []
        self.redraws = 0
        self.writes = 0

    def getCapabilities(self):
        return {"selectElements": True, "revealElements": True, "getSelection": True,
                "getElementMetadata": True, "write": False, "redraw": False, "relayout": False}

    def _resolve(self, targets):
        out = {"resolved": [], "missing": [], "versionMismatch": [], "foreignDiagram": []}
        for target in targets:
            if (target.get("diagramId"), target.get("viewId")) != (self.diagram_id, self.view_id):
                out["foreignDiagram"].append(target)
            elif (target.get("revision"), target.get("contentHash")) != (self.revision, self.content_hash):
                out["versionMismatch"].append(target)
            elif target.get("elementId") not in self._elements:
                out["missing"].append(target)
            else:
                out["resolved"].append(target)
        return out

    def selectElements(self, targets):
        result = self._resolve(targets)
        self._selection = [t["elementId"] for t in result["resolved"]]
        return result

    def revealElements(self, targets, viewport_policy="minimal"):
        result = self._resolve(targets)
        result["viewportPolicy"] = viewport_policy
        return result

    def getSelection(self):
        return [self.target(eid) for eid in self._selection]

    def getElementMetadata(self, targets):
        result = self._resolve(targets)
        return [dict(t, kind=self._elements[t["elementId"]]) for t in result["resolved"]]

    def target(self, element_id):
        return {"diagramId": self.diagram_id, "viewId": self.view_id, "elementId": element_id,
                "revision": self.revision, "contentHash": self.content_hash}

    def unchanged(self):
        return hashlib.sha256(self._svg.encode("utf-8")).hexdigest() == self._digest


class Workbench:
    """`sael.py serve` on an isolated project copy."""

    def __init__(self, project, cache):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "sael.py"), "--project", str(project), "serve", "--port", str(port), "--no-open"],
            env=dict(os.environ, LOCALAPPDATA=str(cache), XDG_CACHE_HOME=str(cache)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.proc.stdout.readline()
        self.base = "http://127.0.0.1:%d" % port
        deadline = time.monotonic() + 120
        while True:
            snapshot = json.loads(urlopen(self.base + "/api/snapshot", timeout=30).read())
            if "snapshotId" in snapshot:
                break
            if time.monotonic() > deadline:
                raise AssertionError("snapshot did not finish")
            time.sleep(0.2)
        self.sid, self.session = snapshot["snapshotId"], snapshot["session"]

    def diagram(self, query=""):
        url = "%s/api/v1/diagram/%s/%s%s" % (self.base, self.sid, ARTIFACT, query)
        try:
            return 200, json.loads(urlopen(Request(url, headers={"X-SAEL-Session": self.session}), timeout=30).read())
        except HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def resolve_selection(self, targets, profile):
        payload = json.dumps(dict(snapshotId=self.sid, profileId=profile,
                                  diagramId=ARTIFACT, targets=targets)).encode("utf-8")
        request = Request(self.base + "/api/v1/diagram/selection-resolve", data=payload,
                          headers={"X-SAEL-Session": self.session, "X-SAEL-Confirm": "yes",
                                   "Origin": self.base, "Content-Type": "application/json"})
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def close(self):
        self.proc.terminate()
        self.proc.wait(timeout=30)
        self.proc.stdout.close()
        self.proc.stderr.close()


def open_editor(bench):
    """Adapter step: load the current revision into the mock, or report unavailable."""
    status, view = bench.diagram()
    if status != 200 or view["stale"]:
        return status, view, None
    editor = FixedMockEditor(ARTIFACT, view["viewId"], view["revision"], view["hash"], view["svg"])
    editor.pins = dict(snapshotId=view["snapshotId"], profileId=view["profileId"],
                       contractVersion=view["contractVersion"])
    return status, view, editor


def requirement_to_targets(bench, editor, requirement):
    status, body = bench.diagram("?requirement=" + requirement)
    assert status == 200, body
    if body["stale"]:
        return []
    return [editor.target(eid) for eid in body["items"]]


def target_to_requirements(bench, editor, target):
    """Only an element the editor resolves at the current revision counts as linked."""
    if editor.selectElements([target])["resolved"] != [target]:
        return None
    status, body = bench.diagram("?element=" + target["elementId"])
    assert status == 200, body
    if body["stale"] or not body["items"]:
        return None
    return body["items"][0]["requirementIds"]


class DiagramEditorRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sael-diagram-contract-"))
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", self.tmp / "project")
        self.svg_path = self.project / "specs/fifo-diagram.svg"
        self.art_path = self.project / ".sael" / (ARTIFACT + ".json")
        self.benches = []

    def tearDown(self):
        for bench in self.benches:
            bench.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def start(self):
        bench = Workbench(self.project, self.tmp / ("cache%d" % len(self.benches)))
        self.benches.append(bench)
        return bench

    def rehash(self, revision):
        record = json.loads(self.art_path.read_text(encoding="utf-8"))
        record["contentHash"] = hashlib.sha256(self.svg_path.read_bytes()).hexdigest()
        record["revision"] = revision
        self.art_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    def edit_keeping_ids(self):
        text = self.svg_path.read_text(encoding="utf-8")
        edited = text.replace('id="write_gate"', 'id="write_gate" opacity="0.9"', 1)
        self.assertNotEqual(edited, text)
        self.svg_path.write_text(edited, encoding="utf-8")

    def disk_digest(self):
        return hashlib.sha256(self.svg_path.read_bytes() + self.art_path.read_bytes()).hexdigest()

    def test_version_pinned_selection_resolves_through_workbench(self):
        bench = self.start()
        _, view, editor = open_editor(bench)
        target = dict(editor.target("write_gate"), **editor.pins)
        self.assertEqual(editor.selectElements([target])["resolved"], [target])
        selection = editor.getSelection()
        self.assertEqual(selection, [editor.target("write_gate")])
        pinned = [dict(item, **editor.pins) for item in selection]
        bad_version = dict(target, revision=target["revision"] + 1)
        missing = dict(target, elementId="absent_element")
        foreign = dict(target, viewId="foreign_view")
        result = bench.resolve_selection(pinned + [bad_version, missing, foreign], view["profileId"])
        self.assertEqual(result["resolved"][0]["target"], target)
        self.assertIn("REQ-FIFO-003-A", result["resolved"][0]["links"][0]["requirementIds"])
        self.assertEqual(result["versionMismatch"], [bad_version])
        self.assertEqual(result["missing"], [missing])
        self.assertEqual(result["foreignDiagram"], [foreign])

    def test_base_round_trip_is_read_only(self):
        before = self.disk_digest()
        bench = self.start()
        status, view, editor = open_editor(bench)
        self.assertEqual(status, 200, view)
        self.assertFalse(view["stale"])
        self.assertEqual((view["viewId"], view["revision"]), ("fifo-functional", 1))
        self.assertEqual(view["mapped"], ["write_gate", "storage", "read_gate", "occupancy"])
        caps = editor.getCapabilities()
        self.assertFalse(caps["write"] or caps["redraw"] or caps["relayout"])
        record = json.loads(self.art_path.read_text(encoding="utf-8"))
        for item in record["diagramView"]["elements"]:
            for requirement in item["requirementIds"]:
                targets = requirement_to_targets(bench, editor, requirement)
                self.assertIn(editor.target(item["elementId"]), targets)
                result = editor.selectElements(targets)
                self.assertEqual(result["resolved"], targets)
                self.assertEqual(editor.getSelection(), targets)
                self.assertEqual(editor.revealElements(targets)["resolved"], targets)
                for target in targets:
                    self.assertIn(requirement, target_to_requirements(bench, editor, target))
        self.assertEqual([m["kind"] for m in editor.getElementMetadata([editor.target("write_gate")])], ["g"])
        unknown = editor.target("no_such_element")
        self.assertEqual(editor.selectElements([unknown])["missing"], [unknown])
        self.assertEqual(editor.getSelection(), [])
        self.assertIsNone(target_to_requirements(bench, editor, unknown))
        self.assertEqual(bench.diagram("?element=no_such_element"), (200, {"stale": False, "items": []}))
        self.assertTrue(editor.unchanged())
        self.assertEqual(editor.redraws + editor.writes, 0)
        self.assertEqual(self.disk_digest(), before)

    def test_edit_without_new_revision_is_stale_not_linked(self):
        self.edit_keeping_ids()
        before = self.disk_digest()
        bench = self.start()
        status, view, editor = open_editor(bench)
        self.assertEqual(status, 200, view)
        self.assertTrue(view["stale"])
        self.assertEqual(view["mapped"], [])
        self.assertIsNone(editor)
        self.assertEqual(bench.diagram("?requirement=REQ-FIFO-003-A"), (200, {"stale": True, "items": []}))
        self.assertEqual(bench.diagram("?element=write_gate"), (200, {"stale": True, "items": []}))
        self.assertEqual(self.disk_digest(), before)

    def test_new_revision_keeps_ids_and_rejects_old_targets(self):
        base = self.start()
        _, _, old_editor = open_editor(base)
        old_targets = [old_editor.target(eid) for eid in ("write_gate", "storage", "read_gate", "occupancy")]
        base.close()
        self.benches.remove(base)
        self.edit_keeping_ids()
        self.rehash(2)
        before = self.disk_digest()
        bench = self.start()
        status, view, editor = open_editor(bench)
        self.assertEqual(status, 200, view)
        self.assertFalse(view["stale"])
        self.assertEqual(view["revision"], 2)
        self.assertEqual(view["mapped"], [t["elementId"] for t in old_targets])
        self.assertNotEqual(view["hash"], old_targets[0]["contentHash"])
        result = editor.selectElements(old_targets)
        self.assertEqual(result["versionMismatch"], old_targets)
        self.assertEqual(result["resolved"], [])
        self.assertIsNone(target_to_requirements(bench, editor, old_targets[0]))
        current = requirement_to_targets(bench, editor, "REQ-FIFO-003-A")
        self.assertEqual(current, [editor.target("write_gate")])
        self.assertEqual(target_to_requirements(bench, editor, current[0]), ["REQ-FIFO-003-A"])
        foreign = dict(current[0], viewId="other-view")
        self.assertEqual(editor.selectElements([foreign])["foreignDiagram"], [foreign])
        self.assertTrue(editor.unchanged())
        self.assertEqual(self.disk_digest(), before)

    def test_deleted_element_is_not_reported_as_success(self):
        text = self.svg_path.read_text(encoding="utf-8")
        deleted = re.sub(r'<g id="occupancy">.*?</g>', "", text, count=1, flags=re.S)
        self.assertNotEqual(deleted, text)
        self.svg_path.write_text(deleted, encoding="utf-8")
        self.rehash(2)
        check = subprocess.run(
            [sys.executable, str(ROOT / "sael.py"), "--project", str(self.project), "check"],
            env=dict(os.environ, LOCALAPPDATA=str(self.tmp / "check-cache"), XDG_CACHE_HOME=str(self.tmp / "check-cache")),
            capture_output=True, text=True, timeout=300)
        self.assertIn("Missing or duplicate diagram element: occupancy", check.stdout + check.stderr)
        bench = self.start()
        status, view, editor = open_editor(bench)
        self.assertEqual(status, 200, view)
        self.assertEqual(view["missingElementIds"], ["occupancy"])
        self.assertNotIn("occupancy", view["mapped"])
        self.assertIn("write_gate", view["mapped"])
        self.assertIsNotNone(editor)
        self.assertEqual(editor.selectElements([editor.target("occupancy")])["missing"],
                         [editor.target("occupancy")])
        status, body = bench.diagram("?element=occupancy")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["items"], [])
        status, body = bench.diagram("?element=write_gate")
        self.assertEqual([i["elementId"] for i in body["items"]], ["write_gate"])


if __name__ == "__main__":
    unittest.main()

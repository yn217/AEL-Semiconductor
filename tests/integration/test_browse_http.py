"""HTTP integration for compact catalogs, hydration, reverse links and source pages."""

import sys as _fixture_sys
from pathlib import Path as _FixturePath
_fixture_sys.path.insert(0, str(_FixturePath(__file__).resolve().parents[1]))
import json
import gzip
import hashlib
import struct
from pathlib import Path
import sys
from threading import Thread
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from urllib.request import urlopen
from urllib.parse import urlencode
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from urllib.request import Request
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from project_write_lock import publication_lock
from provider_test_policy import work_policy
import task_router
from task_router import ProviderSpec


class BrowseHTTPTest(unittest.TestCase):
    def test_browser_favicon_has_no_missing_resource_error(self):
        with urlopen(self.base_url + "/favicon.ico", timeout=5) as response:
            self.assertEqual(response.status, 204)
            self.assertEqual(response.read(), b"")

    def test_window_reports_core_time_and_wire_cache_hit(self):
        path = self.base_url + "/api/browse/" + self.revision + "/window/REQ-FIFO-003-A?compact=1"
        with urlopen(path, timeout=5) as response:
            self.assertIn("window-core;dur=", response.headers["Server-Timing"])
        with urlopen(path, timeout=5) as response:
            self.assertIn("wire-cache-hit", response.headers["Server-Timing"])

    def test_pattern_field_on_eager_snapshot(self):
        base = '/api/browse/' + self.revision
        index = self.model.trace_dock_index
        pattern = index.pattern_ids('REQ-FIFO-003-A')[0]
        with patch.object(self.model, 'browse', None):
            page = self.get(base + '/pattern-field/' + pattern + '?kind=observed&field=CP-01')
            self.assertEqual(page, index.pattern_field_page(pattern, 'observed', 'CP-01'))

    @classmethod
    def setUpClass(cls):
        base = model_loader.load(ROOT / "examples/sync_fifo")
        for i in range(520):
            rid = f"REQ-HTTP-{i:04}"
            base.records[rid] = {"id": rid, "kind": "Requirement", "lifecycle": "active",
                                 "title": "Large catalog", "statement": "Hydrated on selection",
                                 "verificationScope": "leaf", "sourceAnchors": [], "acceptance": [],
                                 "applicability": {"profiles": [base.profile]}, "requiredRelations": []}
        local_provider = ProviderSpec("LOCAL-MODEL", "Local", frozenset({"propose_rtl_links"}),
                                      2 * 1024 * 1024, frozenset({"internal"}), is_local=True)
        class FakeAdapter:
            provider_id = "LOCAL-MODEL"
            model_id = "Local"
            is_local = True

            def __init__(self, model):
                self.model = model

            def generate(self, task, assignment):
                context = json.loads(task.preamble)
                requirement = context["requirements"][0]
                artifact_id = assignment.contexts[0][0].artifact_id
                index = self.model.sv_index(artifact_id)
                node = next(item for item in index.nodes
                            if item["locator"]["nodeKind"] == "ModuleDeclaration"
                            and any(ref.start_byte <= item["startByte"]
                                    and item["endByte"] <= ref.end_byte
                                    for ref, _ in assignment.contexts))
                ref = next(ref for ref, _ in assignment.contexts
                           if ref.start_byte <= node["startByte"] and node["endByte"] <= ref.end_byte)
                return {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                    "profileId": task.profile_id, "templateVersion": "http-fixture-v1",
                    "generatedAt": "2026-12-16T09:00:00+09:00", "unresolved": [],
                    "searchedArtifactIds": [artifact_id], "proposals": [{
                        "requirementId": requirement["requirementId"],
                        "acceptanceId": requirement["acceptance"][0]["id"],
                        "relation": "implemented_by", "targetArtifactId": artifact_id,
                        "rangeId": ref.range_id, "span": node["span"],
                        "role": "module", "rationale": "Validated integration fixture candidate.",
                        "limitations": ["Requires signal-level human review."],
                        "confidence": "candidate"}]}

        adapter = FakeAdapter(base)
        server = SimpleNamespace(project=ROOT / "examples/sync_fifo", profile=None, server_port=8765,
                                 task_providers=(local_provider,), task_adapters={"LOCAL-MODEL": adapter},
                                 ai_work_policy=work_policy())
        cls.state = serve.State(server)
        cls.model = cls.state.publish(base)
        cls.revision = cls.model.snapshot_id
        cls.original_record_count = len(cls.model.records)

    def setUp(self):
        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.project = self.state.project
        self.server.state = self.state
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path):
        with urlopen(self.base_url + path, timeout=5) as response:
            return json.loads(response.read())

    def test_anchor_relocation_preview_http(self):
        path = '/api/browse/' + self.revision + '/relocate-anchor/ANC-SPEC-002'
        result = self.get(path)
        self.assertTrue(result['candidateOnly'])
        self.assertEqual(result['status'], 'candidate')
        self.assertEqual(result['candidates'][0]['startLine'], 35)
        with self.assertRaises(HTTPError) as error:
            self.get(path + '?unexpected=1')
        self.assertEqual(error.exception.code, 400)
        with patch.object(self.state, 'source_for', return_value=None):
            model = self.state.versions[0]
            anchor = model.records['ANC-SPEC-002']
            changed = dict(anchor, snapshot=dict(anchor['snapshot'], contentHash='0'*64))
            with patch.dict(model.records, {'ANC-SPEC-002': changed}):
                with self.assertRaises(HTTPError) as error:
                    self.get(path)
                self.assertEqual(error.exception.code, 404)

    def test_batch_anchor_relocation_preview_http(self):
        base = '/api/browse/' + self.revision + '/relocate-anchors/ART-RTL'
        result = self.get(base + '?ids=ANC-RTL-WR-GUARD,ANC-RTL-WR-PTR')
        self.assertEqual(set(result['anchors']), {'ANC-RTL-WR-GUARD', 'ANC-RTL-WR-PTR'})
        self.assertTrue(all(item['candidateOnly'] for item in result['anchors'].values()))
        for query in ('?ids=ANC-RTL-WR-GUARD,ANC-RTL-WR-GUARD', '?unexpected=1'):
            with self.assertRaises(HTTPError) as error:
                self.get(base + query)
            self.assertEqual(error.exception.code, 400)
        with self.assertRaises(HTTPError) as error:
            self.get(base + '?ids=ANC-SPEC-002')
        self.assertEqual(error.exception.code, 404)

    def test_preview_position_http(self):
        source = self.state.versions[0].sources['ART-RTL']
        token = hashlib.sha256(repr(source.stamp).encode()).hexdigest()
        params = dict(snapshot=self.revision, artifact='ART-RTL', offset=0, version=token)

        def fetch(query, authenticated=True):
            headers = {'X-SAEL-Session': self.state.token} if authenticated else {}
            request = Request(self.base_url + '/api/v1/preview-position?' + urlencode(query), headers=headers)
            with urlopen(request, timeout=5) as response:
                return json.loads(response.read())

        self.assertEqual(fetch(params)['line'], 1)
        for query, authenticated, status in ((dict(params, version='0' * 64), True, 409),
                                             (dict(params, snapshot='old'), True, 409),
                                             (dict(params, offset=-1), True, 400),
                                             (params, False, 401)):
            with self.subTest(query=query, authenticated=authenticated), self.assertRaises(HTTPError) as error:
                fetch(query, authenticated)
            self.assertEqual(error.exception.code, status)

    @unittest.expectedFailure
    def test_interaction_case_exposes_anchor_links_without_inventing_any_http(self):
        request = Request(self.base_url + '/api/v1/interaction-preview?' + urlencode(
            dict(snapshot=self.revision, case='OPC-FIFO-01', start=0, size=5)),
            headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=10) as response:
            data = json.loads(response.read())
        refs = {r for e in data['case']['expectations'] for r in e['sourceAnchorRefs']}
        self.assertTrue(refs)
        self.assertEqual(set(data['relatedLinks']), set(data['anchors']))
        self.assertLessEqual(set(data['anchors']), refs)
        for ref, group in data['relatedLinks'].items():
            self.assertGreaterEqual(group['total'], len(group['items']))
            for link in group['items']:
                self.assertIn(link['reviewState'], ('proposed', 'approved', 'confirmed', 'accepted'))
                self.assertTrue(link['requirementId'] and link['artifactKind'])
        # The fixture's traces have no recorded review, so every link must be shown as a proposal.
        links = [l for g in data['relatedLinks'].values() for l in g['items']]
        self.assertTrue(links)
        self.assertEqual({l['reviewState'] for l in links}, {'proposed'})
        self.assertIn('rtl', {l['artifactKind'] for l in links})
        self.assertEqual({r: g['total'] for r, g in data['relatedLinks'].items()},
                         {'ANC-SPEC-003-A': 28, 'ANC-SPEC-003-B': 29, 'ANC-SPEC-007': 27})
        self.assertEqual({r: len(g['items']) for r, g in data['relatedLinks'].items()},
                         {r: g['total'] for r, g in data['relatedLinks'].items()})

    @unittest.expectedFailure
    def test_interaction_preview_gaps_flag_http(self):
        def fetch(query):
            request = Request(self.base_url + '/api/v1/interaction-preview?' + urlencode(dict(snapshot=self.revision, **query)),
                              headers={'X-SAEL-Session': self.state.token})
            with urlopen(request, timeout=10) as response:
                return json.loads(response.read())

        everything = fetch(dict(start=0, size=100))
        gaps = fetch(dict(start=0, size=100, gaps=1))
        self.assertTrue(everything['cases'])
        self.assertTrue(all('gaps' in c for c in everything['cases']))
        self.assertEqual({c['id'] for c in gaps['cases']}, {c['id'] for c in everything['cases'] if c['gaps']})
        self.assertEqual(gaps['total'], len(gaps['cases']))
        for query in (dict(start=0, size=100, gaps=2), dict(case='OPC-FIFO-01', start=0, size=5, gaps=1),
                      dict(row=0, col=0, size=5, relation='same_edge', gaps=1)):
            with self.subTest(query=query), self.assertRaises(HTTPError) as error:
                fetch(query)
            self.assertEqual(error.exception.code, 400)

    def test_gaps_http_lists_unreviewed_candidates_by_group(self):
        def fetch(query):
            request = Request(self.base_url + '/api/v1/gaps?' + urlencode(dict(snapshot=self.revision, **query)),
                              headers={'X-SAEL-Session': self.state.token})
            with urlopen(request, timeout=10) as response:
                return json.loads(response.read())

        page = fetch(dict(start=0, size=100, group='basis_unconfirmed'))
        self.assertEqual({g['group'] for g in page['gaps']} - {'basis_unconfirmed'}, set())
        self.assertEqual(page['total'], len(page['gaps']))
        self.assertEqual({g['reviewState'] for g in page['gaps']} - {'candidate'}, set())
        self.assertEqual((page['confirmed'], page['resolved']), (0, 0))
        whole = fetch(dict(start=0, size=100))
        self.assertEqual(whole['total'], sum(whole['counts'].values()))
        self.assertEqual(sum(page['counts'].values()), sum(fetch(dict(start=0, size=1, group=g))['total']
                                                         for g in ('undefined', 'basis_unconfirmed', 'conflict')))
        for query in (dict(start=0, size=100, group='resolved'), dict(start=0, size=0), dict(start=0, size=101),
                      dict(start=0, size=5, extra=1)):
            with self.subTest(query=query), self.assertRaises(HTTPError) as error:
                fetch(query)
            self.assertEqual(error.exception.code, 400)

    @unittest.expectedFailure
    def test_elaboration_reports_config_digest_and_unresolved_list(self):
        request = Request(self.base_url + '/api/elaboration/' + self.revision, headers={'X-SAEL-Session': self.state.token})
        with urlopen(request, timeout=60) as response:
            first = json.loads(response.read())
        self.assertRegex(first['configDigest'], r'^[0-9a-f]{64}$')
        self.assertEqual(set(first['configParts']), {'tops', 'defines', 'parameters', 'includeDirs', 'sources', 'includes'})
        for digest in first['configParts'].values():
            self.assertRegex(digest, r'^[0-9a-f]{64}$')
        self.assertIsInstance(first['unresolved'], list)
        self.assertEqual(first['errorCount'] >= len(first['unresolved']), True)
        with urlopen(request, timeout=60) as response:
            second = json.loads(response.read())
        self.assertEqual(second['configDigest'], first['configDigest'])
        self.assertEqual(second['configParts'], first['configParts'])  # the cached result keeps its parts
        self.assertEqual(second['fileDigests'], first['fileDigests'])
        self.assertTrue(first['fileDigests'])                                   # one sha256 per source/include id
        for key, digest in first['fileDigests'].items():
            self.assertRegex(digest, r'^[0-9a-f]{64}$')
            self.assertTrue(key)

    def test_status_identifies_core_instance_without_write_token(self):
        snapshot = self.get("/api/snapshot")
        status = self.get("/api/status")
        self.assertEqual(snapshot["instanceId"], status["instanceId"])
        self.assertEqual(status["instanceId"], self.state.instance_id)
        self.assertNotEqual(status["instanceId"], self.state.token)
        self.assertNotIn("session", status)

    def test_trace_dock_assets(self):
        with urlopen(self.base_url + "/trace-edges.mjs", timeout=5) as response:
            self.assertIn(b"traceEdges", response.read())
        with urlopen(self.base_url + "/trace-dock.mjs", timeout=5) as response:
            self.assertIn(b"setupTraceDock", response.read())
        with urlopen(self.base_url + "/", timeout=5) as response:
            html = response.read()
        self.assertIn(b'id="trace-dock-body" data-trace-body hidden', html)

    def test_publication_busy_returns_conflict_for_write_routes(self):
        origin = self.base_url
        headers = {"Origin": origin, "Content-Type": "application/json",
                   "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"}
        with publication_lock(self.state.project):
            for route in ("manual-requirements", "proposals", "gap-drafts"):
                with self.subTest(route=route):
                    request = Request(origin + "/api/v1/" + route, data=b"{}",
                                      method="POST", headers=headers)
                    with self.assertRaises(HTTPError) as error:
                        urlopen(request, timeout=10)
                    self.assertEqual(error.exception.code, 409)

    def test_rtl_structural_candidates(self):
        query = dict(snapshot=self.revision, artifact="ART-RTL", module="sync_fifo",
                     symbol="rd_accept", mode="write")
        def fetch(params):
            request = Request(self.base_url + "/api/v1/rtl-candidates?" + urlencode(params),
                              headers={"X-SAEL-Session": self.state.token})
            with urlopen(request, timeout=5) as response:
                return json.loads(response.read())
        page = fetch(query)
        self.assertEqual(page["evidence"], "syntax_only")
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["candidates"][0]["symbol"], "sync_fifo.rd_accept")
        trace = fetch(dict(query, mode="upstream", symbol="rd_ptr"))
        self.assertTrue(any(e["source"] == "rd_accept" and e["target"] == "rd_ptr"
                            for e in trace["edges"]))
        with self.assertRaises(HTTPError) as error:
            fetch(dict(query, snapshot="old"))
        self.assertEqual(error.exception.code, 409)

    def test_requirement_rtl_candidates(self):
        query = dict(snapshot=self.revision, artifact="ART-RTL", module="sync_fifo",
                     requirement="REQ-FIFO-002")
        request = Request(self.base_url + "/api/v1/rtl-candidates?" + urlencode(query),
                          headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            page = json.loads(response.read())
        self.assertEqual(page["requirementId"], "REQ-FIFO-002")
        self.assertEqual(page["evidence"], "observable_name_and_syntax_only")
        self.assertIn("ANC-SPEC-002", page["sourceAnchors"])
        self.assertTrue(any(s["anchorId"] == "ANC-SPEC-002" and s["artifact"] == "ART-SPEC"
                            and s["span"]["startLine"] > 0 for s in page["sources"]))
        self.assertTrue(all(g["acceptanceIds"] == ["AC-01"] for g in page["groups"]))
        self.assertEqual(page["conditions"][0]["tree"]["kind"], "and")
        self.assertEqual(page["conditions"][0]["timing"]["kind"], "phase_labels")
        self.assertEqual(page["conditions"][0]["reviewState"], "candidate")
        self.assertTrue(any(g["signal"] == "rd_accept" and g["mode"] == "write" and g["total"]
                            for g in page["groups"]))
        self.assertTrue(any(g["signal"] == "rd_ptr" and g["mode"] == "write" and g["total"]
                            for g in page["groups"]))
        self.assertTrue(any(g["signal"] == "empty" and g["mode"] == "read" and g["total"]
                            and g["signalRoles"] == ["condition"] for g in page["groups"]))
        condition_query = dict(query, condition="AC-01")
        request = Request(self.base_url + "/api/v1/rtl-candidates?" + urlencode(condition_query),
                          headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            related = json.loads(response.read())
        self.assertEqual(related["symbols"], ["empty", "rd_en", "rst_n"])
        self.assertTrue(any("empty" in c["matchedSymbols"] for p in related["pages"] for c in p["candidates"]))
        query["requirement"] = "REQ-FIFO-003-A"
        request = Request(self.base_url + "/api/v1/rtl-candidates?" + urlencode(dict(query, condition="AC-01")),
                          headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            related = json.loads(response.read())
        hypotheses = [c["hypothesis"] for p in related["pages"] for c in p["candidates"] if "hypothesis" in c]
        self.assertTrue(any(h.get("assumedTarget", {}).get("spec") == "wr_accept" for h in hypotheses))
        request = Request(self.base_url + "/api/v1/rtl-candidates?" + urlencode(query),
                          headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            page = json.loads(response.read())
        checks = [check for group in page["groups"] for candidate in group["candidates"]
                  for check in candidate.get("checks", [])]
        self.assertTrue(any(c["status"] == "consistent_two_state" for c in checks))
        self.assertTrue(any(c.get("fourState", {}).get("status") == "consistent_when_guard_true" for c in checks))

    def test_snapshot_reuses_private_compressed_payload(self):
        self.assertEqual(gzip.decompress(self.model.payload_gzip), self.model.payload)
        with patch.object(serve.gzip, "compress", side_effect=AssertionError("unexpected recompression")):
            for _ in range(2):
                request = Request(self.base_url + "/api/snapshot", headers={"Accept-Encoding": "gzip"})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    self.assertEqual(response.headers["Content-Encoding"], "gzip")
                    self.assertEqual(gzip.decompress(response.read()), self.model.payload)
            with urlopen(self.base_url + "/api/snapshot", timeout=5) as response:
                self.assertIsNone(response.headers.get("Content-Encoding"))
                self.assertEqual(response.read(), self.model.payload)

    def test_compact_windows_defer_review_digests(self):
        base = "/api/browse/" + self.revision
        with patch.object(self.model, "target_digest", wraps=self.model.target_digest) as digest:
            window = self.get(base + "/window/REQ-FIFO-003-A?compact=1")
            page = self.get(base + "/pattern-page/REQ-FIFO-003-A?compact=1")
            digest.assert_not_called()
            trace = next(r for r in window["records"] if r["kind"] == "Trace")
            pattern = next(r for r in page["records"] if r["kind"] == "VerificationPattern")
            self.assertNotIn("targetDigest", trace)
            self.assertNotIn("targetDigest", pattern)
            full_trace = self.get(base + "/trace/" + trace["id"])
            full_pattern = self.get(base + "/pattern/" + pattern["id"])
            self.assertEqual(digest.call_count, 2)
            self.assertTrue(full_trace["targetDigest"])
            self.assertTrue(full_pattern["targetDigest"])
        full_window = self.get(base + "/window/REQ-FIFO-003-A")
        self.assertTrue(next(r for r in full_window["records"] if r["id"] == trace["id"])["targetDigest"])

    def test_paged_browse_responses_match_openapi(self):
        from jsonschema import Draft202012Validator
        api = json.loads((ROOT / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        base = "/api/browse/" + self.revision
        traces = self.get(base + "/verified-traces/REQ-FIFO-003-A")
        trace = traces['items'][0]
        pattern = trace['to']['id']
        cases = [
            ('BrowseWindow', self.get(base + '/window/REQ-FIFO-003-A?compact=1')),
            ('BrowsePatternPage', self.get(base + '/pattern-page/REQ-FIFO-003-A?compact=1')),
            ('BrowseTracePage', traces),
            ('BrowseOwnerPage', self.get(base + '/pattern-owners/' + pattern)),
            ('BrowseTracePreview', self.get(base + '/trace-preview/' + trace['id'])),
            ('BrowsePatternFieldPage', self.get(base + '/pattern-field/' + pattern + '?kind=observed&field=CP-01')),
        ]
        for schema, data in cases:
            with self.subTest(schema=schema):
                Draft202012Validator({'$ref': '#/components/schemas/' + schema,
                                      'components': api['components']}).validate(data)
        for route in ('trace-preview/' + trace['id'], 'pattern-owners/' + pattern,
                      'verified-traces/REQ-FIFO-003-A', 'pattern-field/' + pattern,
                      'pattern-page/REQ-FIFO-003-A'):
            with self.subTest(route=route), self.assertRaises(HTTPError) as invalid:
                self.get(base + '/' + route + '?start=0&a=1&b=2&c=3')
            self.assertEqual(invalid.exception.code, 400)

    def test_pattern_owners_http(self):
        base = "/api/browse/" + self.revision
        page = self.get(base + "/pattern-owners/VP-FIFO-003-01?start=0")
        self.assertIn("REQ-FIFO-003-A", page["items"])
        self.assertLessEqual(len(page["items"]), 20)
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "/pattern-owners/VP-FIFO-003-01?start=-1")
        self.assertEqual(invalid.exception.code, 400)

    def test_verified_trace_pages_http(self):
        base = "/api/browse/" + self.revision
        page = self.get(base + "/verified-traces/REQ-FIFO-003-A?start=0")
        self.assertGreater(page["total"], 0)
        pattern = page["items"][0]["to"]["id"]
        related = self.get(base + "/verified-traces/" + pattern + "?start=0")
        self.assertGreater(related["total"], 0)
        self.assertLessEqual(len(related["items"]), 20)
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "/verified-traces/REQ-FIFO-003-A?start=-1")
        self.assertEqual(invalid.exception.code, 400)

    def test_review_trace_pages_http(self):
        base = "/api/browse/" + self.revision + "/review-traces"
        page = self.get(base + "?q=REQ-FIFO-003-A&state=proposed&size=2")
        self.assertGreater(page["total"], 0)
        self.assertLessEqual(len(page["items"]), 2)
        self.assertTrue(all(row["reviewState"] == "proposed" for row in page["items"]))
        implemented = self.get(base + "?state=all&relation=implemented_by&size=100")
        self.assertGreater(implemented["total"], 0)
        self.assertTrue(all(row["relation"] == "implemented_by" for row in implemented["items"]))
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "?relation=invalid")
        self.assertEqual(invalid.exception.code, 400)
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "?state=invalid")
        self.assertEqual(invalid.exception.code, 400)

    def test_review_search_reuses_snapshot_results(self):
        index = self.model.browse
        index.review_search_cache.clear()
        index.review_search_weight = 0
        with patch.object(index, "_review_text_index", wraps=index._review_text_index) as build:
            first = index.review_trace_page("REQ-FIFO-003-A", "proposed", 0, 1)
            second = index.review_trace_page("req-fifo-003-a", "proposed", 1, 1)
            self.assertEqual(build.call_count, 1)
        self.assertGreater(first["total"], 1)
        self.assertEqual(first["total"], second["total"])
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])

    def test_anchor_trace_pages_http(self):
        base = "/api/browse/" + self.revision + "/anchor-traces/ANC-RTL-WR-ACCEPT"
        first = self.get(base + "?start=0&size=1")
        second = self.get(base + "?start=1&size=1")
        self.assertGreater(first["total"], 1)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        self.assertEqual(first["total"], second["total"])
        self.assertEqual(self.get(base + "?start=999")["items"], [])
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "?size=101")
        self.assertEqual(invalid.exception.code, 400)

    def test_trace_preview_http(self):
        base = "/api/browse/" + self.revision
        window = self.get(base + "/window/REQ-FIFO-003-A?compact=1")
        trace = next(r for r in window["records"] if r["kind"] == "Trace")
        from wire_cache import WireCache
        with patch.object(self.model.browse, "wire_cache", WireCache()), \
             patch.object(serve.reviews, "describe", wraps=serve.reviews.describe) as describe:
            preview = self.get(base + "/trace-preview/" + trace["id"] + "?start=0")
            self.get(base + "/trace-preview/" + trace["id"] + "?start=20")
            self.assertEqual(describe.call_count, 1)
        full = self.get(base + "/trace/" + trace["id"])
        self.assertEqual(preview["trace"]["targetDigest"], full["targetDigest"])
        self.assertNotIn("anchors", preview["trace"])
        self.assertLessEqual(len(preview["preview"]["ids"]), 20)
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "/trace-preview/" + trace["id"] + "?start=-1")
        self.assertEqual(invalid.exception.code, 400)

    def test_compact_windows_reuse_encoded_response(self):
        from wire_cache import WireCache
        index = self.model.browse
        base = "/api/browse/" + self.revision
        with patch.object(index, "wire_cache", WireCache()), \
             patch.object(index, "window", wraps=index.window) as window, \
             patch.object(index, "pattern_page", wraps=index.pattern_page) as patterns:
            for _ in range(2):
                self.get(base + "/window/REQ-FIFO-003-A?compact=1")
                self.get(base + "/pattern-page/REQ-FIFO-003-A?compact=1")
            self.assertEqual(window.call_count, 1)
            # The window can itself ask for a pattern page when compacted.
            self.assertGreaterEqual(patterns.call_count, 1)
            count = patterns.call_count
            self.get(base + "/pattern-page/REQ-FIFO-003-A?compact=1")
            self.assertEqual(patterns.call_count, count)

    def test_deferred_pattern_field_http(self):
        from collections import OrderedDict
        import browse
        from wire_cache import WireCache
        index = self.model.browse
        base = "/api/browse/" + self.revision
        with patch.object(browse, "PATTERN_LINK_DEFER", 0), \
             patch.object(index, "pattern_field_summaries", OrderedDict()), \
             patch.object(index, "wire_cache", WireCache()):
            window = self.get(base + "/window/REQ-FIFO-003-A?compact=1")
            pattern, fields = next(iter(window["deferredPatterns"].items()))
            field = fields[0]
            query = urlencode(dict(kind=field["kind"], field=field["field"], start=0))
            page = self.get(base + "/pattern-field/" + pattern + "?" + query)
            self.assertEqual(page["total"], field["total"])
            self.assertTrue(page["items"][0]["anchor"]["valid"])
            for name, approved in (("candidateFirst", False), ("approvedFirst", True)):
                for kind, anchor in field[name].items():
                    self.assertEqual(index.records[anchor["artifact"]]["artifactKind"], kind)
                    self.assertTrue(any(item["anchor"]["id"] == anchor["id"] and
                                        item["approved"] == approved for item in page["items"]))

    def test_verification_approved_range_contract(self):
        base = "/api/browse/" + self.revision
        page = self.get(base + "/verification/REQ-FIFO-003-A?kind=sva")
        self.assertIn("followActive", page)
        self.assertLessEqual(page["followCount"], page["activeCount"])
        query = urlencode({"artifact": "ART-SVA", "first": 1, "last": 100,
                           "kind": "sva", "approved": "1"})
        spans = self.get(base + "/verification-ranges/REQ-FIFO-003-A?" + query)
        if page["followCount"] == 0:
            self.assertEqual(spans, [])
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + "/verification-ranges/REQ-FIFO-003-A?" + query.replace("approved=1", "approved=0"))
        self.assertEqual(invalid.exception.code, 400)

    def test_verification_tests_group_contract(self):
        base = "/api/browse/" + self.revision
        page = self.get(base + "/verification/REQ-FIFO-003-A?kind=tests")
        self.assertLessEqual(page['followCount'], page['activeCount'])
        query = urlencode(dict(artifact='ART-SVA', first=1, last=100, kind='tests', approved=1))
        self.assertEqual(self.get(base + "/verification-ranges/REQ-FIFO-003-A?" + query), [])

    def test_pattern_catalog_contract(self):
        base = '/api/browse/' + self.revision + '/pattern-catalog/REQ-FIFO-002'
        page = self.get(base + '?q=empty&sort=title&desc=1&start=0')
        self.assertGreater(page['total'], 0)
        from jsonschema import Draft202012Validator
        from pathlib import Path
        import json
        api = json.loads((Path(__file__).resolve().parents[2] / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        schema = api['paths']['/api/browse/{snapshot}/pattern-catalog/{requirement}']['get']['responses']['200']['content']['application/json']['schema']
        Draft202012Validator(schema).validate(page)
        self.assertTrue(all('checkpointStates' in p['verification'] for p in page['items']))
        self.assertTrue(all(p['verification']['profileApplicable'] for p in page['items']))
        self.assertEqual(self.get(base + '?scope=all')['total'], self.get(base + '?scope=profile')['total'])
        with self.assertRaises(HTTPError) as scope_error:
            self.get(base + '?scope=unknown')
        self.assertEqual(scope_error.exception.code, 400)
        self.assertTrue(all('empty' in (p['id'] + p['title'] + p['method']).lower() for p in page['items']))
        with self.assertRaises(HTTPError) as invalid:
            self.get(base + '?sort=unsupported')
        self.assertEqual(invalid.exception.code, 400)

    def test_candidate_preview_is_not_an_approved_follow(self):
        page = self.model.browse.impact_page("REQ-FIFO-003-A")
        self.assertIsNone(page["followAnchor"])
        self.assertEqual(page["previewAnchor"]["id"], "ANC-RTL-WR-ACCEPT")
        self.assertTrue(page["previewAnchor"]["valid"])
        path = "/api/browse/" + self.revision + "/impact-ranges/REQ-FIFO-003-A"
        self.assertEqual(self.get(path + "?artifact=ART-RTL&first=1&last=100&approved=1"), [])

    def test_implementation_approved_range_contract(self):
        path = ("/api/browse/" + self.revision +
                "/impact-ranges/REQ-FIFO-003-A?artifact=ART-RTL&first=1&last=100&approved=1")
        self.assertEqual(self.get(path), [])
        with self.assertRaises(HTTPError) as invalid:
            self.get(path.replace("approved=1", "approved=0"))
        self.assertEqual(invalid.exception.code, 400)

    def test_requirement_source_range_contract(self):
        rid = "REQ-FIFO-002"
        index = self.model.browse
        aid = index.records[rid]["sourceAnchors"][0]
        anchor = index.anchors[aid]
        span = anchor["snapshot"]["span"]
        path = (f"/api/browse/{self.revision}/source-ranges/{rid}"
                f"?artifact={anchor['artifact']}&first={span['startLine']}&last={span['startLine']}")
        rows = self.get(path)
        self.assertTrue(any(r["snapshot"]["span"] == span for r in rows))
        with self.assertRaises(HTTPError) as invalid:
            self.get(path + "&proposed=1")
        self.assertEqual(invalid.exception.code, 400)

    def test_requirement_source_files_contract(self):
        path = f"/api/browse/{self.revision}/source-files/REQ-FIFO-002"
        page = self.get(path)
        self.assertGreater(page["total"], 0)
        self.assertEqual(self.get(path + "?q=NO-SUCH-SOURCE")["total"], 0)
        with self.assertRaises(HTTPError) as invalid:
            self.get(path + "?start=-1")
        self.assertEqual(invalid.exception.code, 400)

    def test_requirement_source_locations_contract(self):
        rid = "REQ-FIFO-002"
        index = self.model.trace_dock_index
        anchor = index.anchors[index.records[rid]["sourceAnchors"][0]]
        path = (f"/api/browse/{self.revision}/source-locations/{rid}"
                f"?artifact={anchor['artifact']}")
        page = self.get(path)
        self.assertIn(anchor["id"], [a["id"] for a in page["items"]])
        with self.assertRaises(HTTPError) as invalid:
            self.get(path + "&start=-1")
        self.assertEqual(invalid.exception.code, 400)

    def test_implementation_proposed_ranges_are_separate_from_approved(self):
        path = ("/api/browse/" + self.revision +
                "/impact-ranges/REQ-FIFO-002?artifact=ART-RTL&first=1&last=100")
        proposed = self.get(path + "&proposed=1")
        self.assertGreaterEqual(len(proposed), 2)
        self.assertEqual(self.get(path + "&approved=1"), [])
        for suffix in ("&proposed=0", "&proposed=1&approved=1"):
            with self.assertRaises(HTTPError) as invalid:
                self.get(path + suffix)
            self.assertEqual(invalid.exception.code, 400)

    def test_trace_edge_window_uses_exact_direct_anchors_and_state(self):
        path = "/api/browse/" + self.revision + "/impact-edges/REQ-FIFO-002?"
        query = dict(artifact="ART-RTL", first=1, last=100, state="proposed")
        edges = self.get(path + urlencode(query))
        self.assertTrue(edges)
        self.assertTrue(all(e["owner"] == "REQ-FIFO-002" and e["state"] == "proposed"
                            and e["dest"]["artifact"] == "ART-RTL" for e in edges))
        self.assertEqual(self.get(path + urlencode(dict(query, state="approved"))), [])
        span = edges[0]["dest"]["snapshot"]["span"]
        narrowed = self.get(path + urlencode(dict(query, first=span["startLine"], last=span["startLine"])))
        self.assertIn(edges[0]["dest"]["id"], [e["dest"]["id"] for e in narrowed])
        for invalid in (dict(query, state="stale"), dict(query, last=193)):
            with self.assertRaises(HTTPError) as error:
                self.get(path + urlencode(invalid))
            self.assertEqual(error.exception.code, 400)
        source_query = dict(query, sourceArtifact="ART-SPEC", sourceFirst=1, sourceLast=100)
        self.assertTrue(self.get(path + urlencode(source_query)))
        # Both horizontal panes can exclude clipped endpoints in the same
        # request. This is eleven distinct query fields.
        source_id, dest_id = edges[0]["source"]["id"], edges[0]["dest"]["id"]
        clipped = self.get(path + urlencode(dict(source_query, grouped=1, direct=1,
                                                excludeSource=source_id, excludeDest=dest_id)))
        self.assertTrue(all(source["id"] != source_id for group in clipped["groups"] for source in group["sources"]))
        self.assertTrue(all(dest["id"] != dest_id for group in clipped["groups"] for dest in group["destinations"]))
        self.assertEqual(self.get(path + urlencode(dict(source_query, sourceFirst=1000, sourceLast=1001))), [])
        with self.assertRaises(HTTPError) as invalid:
            self.get(path + urlencode(dict(query, sourceArtifact="ART-SPEC")))
        self.assertEqual(invalid.exception.code, 400)

    def test_rtl_fold_window_is_bound_to_source_hash_and_line_budget(self):
        model = self.state.versions[0]
        query = dict(artifact="ART-RTL", hash=model.sources["ART-RTL"].hash, first=1, last=100)
        def get_fold(params):
            request = Request(self.base_url + "/api/v1/sv-fold-window?" + urlencode(params),
                              headers={"X-SAEL-Session": self.state.token})
            with urlopen(request, timeout=5) as response:
                return json.load(response)
        result = get_fold(query)
        self.assertEqual(result["items"][0]["name"], "sync_fifo")
        self.assertGreater(result["items"][0]["endLine"], result["items"][0]["line"])
        details = get_fold(dict(query, first=30, last=65, moduleLine=2))["items"]
        self.assertTrue(any(item["name"] == "AlwaysFFBlock" and item["line"] == 33 for item in details))
        self.assertTrue(any(item["name"] == "ConditionalStatement" and item["line"] == 34 for item in details))
        for changes, status in ((dict(last=193), 400), (dict(hash="0" * 64), 409),
                                (dict(artifact="ART-SPEC", hash=model.sources["ART-SPEC"].hash), 409),
                                (dict(moduleLine=3), 409)):
            with self.assertRaises(HTTPError) as error:
                get_fold(dict(query, **changes))
            self.assertEqual(error.exception.code, status)

    def test_direct_trace_index_preserves_distinct_relationships_without_visiting_children(self):
        from browse import BrowseIndex
        from collections import OrderedDict
        from threading import Lock
        index = BrowseIndex.__new__(BrowseIndex)
        def anchor(aid, artifact):
            return dict(id=aid, artifact=artifact, valid=True, snapshot={"span": dict(
                startLine=1, startColumn=1, endLine=1, endColumn=5)})
        class NoChildren(dict):
            def get(self, *args):
                raise AssertionError("Direct trace lookup must not traverse descendants")
        index.records = {"REQ": dict(kind="Requirement", sourceAnchors=["SRC"])}
        index.anchors = {"SRC": anchor("SRC", "SPEC"), "DST": anchor("DST", "RTL")}
        index.parents = NoChildren()
        index.impact_links = {"REQ": [dict(id=tid, relation="implemented_by", reviewState="approved",
            anchors=[dict(anchorId="DST")]) for tid in ("TRACE-A", "TRACE-B")]}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds = {}
        index.impact_lock = Lock()
        result = index.trace_edge_window("REQ", "RTL", 1, 1, "approved", "SPEC", 1, 1,
                                         grouped=True, direct_only=True)
        self.assertEqual([group["trace"] for group in result["groups"]], ["TRACE-A", "TRACE-B"])
        for tid in ("TRACE-A", "TRACE-B"):
            index.records[tid] = dict(id=tid, kind="Trace", relation="implemented_by", reviewState="approved",
                anchors=[dict(anchorId="DST")], **{"from": {"id": "REQ"}})
        selected = index.trace_edge_window("REQ", "RTL", 1, 1, "approved", "SPEC", 1, 1,
            grouped=True, direct_only=True, selected_traces=("TRACE-B",))
        self.assertEqual([group["trace"] for group in selected["groups"]], ["TRACE-B"])
        index.records["TRACE-B"]["reviewState"] = "proposed"
        index._cached_impact(("trace-edges", "REQ"), dict)["edgeIndexes"].clear()
        mixed = index.trace_edge_window("REQ", "RTL", 1, 1, "approved", "SPEC", 1, 1,
            grouped=True, direct_only=True, selected_traces=("TRACE-A", "TRACE-B"))
        self.assertEqual({group["trace"] for group in mixed["groups"]}, {"TRACE-A", "TRACE-B"})
        offscreen = index.trace_edge_window("REQ", "RTL", 2, 2, "approved", "SPEC", 2, 2,
            grouped=True, direct_only=True, selected_traces=("TRACE-A", "TRACE-B"))["offscreen"]
        self.assertEqual((offscreen["state"], offscreen["above"]), ("selected", 2))
        self.assertEqual((offscreen["source"]["state"], offscreen["source"]["above"]), ("selected", 1))
        self.assertEqual(offscreen["aboveTarget"]["span"]["startLine"], 1)

    @unittest.expectedFailure
    def test_trace_edge_window_beyond_first_candidate_page(self):
        from browse import BrowseIndex
        from collections import OrderedDict
        from threading import Lock
        index = BrowseIndex.__new__(BrowseIndex)
        def anchor(aid, artifact, line):
            return dict(id=aid, artifact=artifact, valid=True, snapshot={"span": dict(
                startLine=line, startColumn=1, endLine=line, endColumn=5)})
        source = anchor("SPEC", "SPEC-FILE", 1)
        targets = [anchor(f"RTL-{n}", "RTL-FILE", n + 1) for n in range(400)]
        index.records = {"REQ": dict(kind="Requirement", sourceAnchors=["SPEC"])}
        index.anchors = {a["id"]: a for a in [source, *targets]}
        index.impact_links = {"REQ": [dict(id="TRACE", relation="implemented_by",
            reviewState="proposed", anchors=[dict(anchorId=a["id"]) for a in targets])]}
        index.trace_edge_cache = OrderedDict()
        index.impact_builds = {}
        index.impact_lock = Lock()
        index.implementation = lambda rid: self.fail("Trace edges must not build the impact graph")
        edges = index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "proposed")
        self.assertEqual([e["dest"]["id"] for e in edges], ["RTL-349", "RTL-350"])
        with patch("browse.IntervalIndex", side_effect=AssertionError("small source needs no tree")):
            edges = index.trace_edge_window("REQ", "RTL-FILE", 350, 350, "proposed", "SPEC-FILE", 1, 1)
        self.assertEqual([(e["source"]["id"], e["dest"]["id"]) for e in edges], [("SPEC", "RTL-349")])
        self.assertEqual(index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "approved"), [])
        sources = [anchor(f"SPEC-{n}", "SPEC-FILE", n + 1) for n in range(400)]
        index.records["REQ"]["sourceAnchors"] = [a["id"] for a in sources]
        index.anchors.update({a["id"]: a for a in sources})
        edges = index.trace_edge_window("REQ", "RTL-FILE", 350, 350, "proposed", "SPEC-FILE", 390, 390)
        self.assertEqual([(e["source"]["id"], e["dest"]["id"]) for e in edges], [("SPEC-389", "RTL-349")])
        index.parents = {"REQ": ["CHILD"], "CHILD": ["REQ"]}
        index.records["CHILD"] = dict(kind="Requirement", sourceAnchors=["SPEC-1"])
        index.impact_links["CHILD"] = [dict(id="CHILD-TRACE", relation="implemented_by",
            reviewState="approved", anchors=[dict(anchorId="RTL-349")])]
        index.trace_edge_cache.clear()
        edges = index.trace_edge_window("REQ", "RTL-FILE", 350, 350, "approved", "SPEC-FILE", 2, 2)
        self.assertEqual([(e["owner"], e["source"]["id"]) for e in edges], [("CHILD", "SPEC-1")])
        self.assertEqual(index.trace_edge_window("REQ", "RTL-FILE", 350, 350, "approved",
                         "SPEC-FILE", 2, 2, grouped=True, direct_only=True),
                         dict(groups=[], overflow=False))
        # Nine sources for one destination must preserve the overflow signal.
        index.parents = {}
        index.records["REQ"]["sourceAnchors"] = [a["id"] for a in sources]
        for source in sources:
            source["snapshot"]["span"]["startLine"] = 1
            source["snapshot"]["span"]["endLine"] = 1
        index.trace_edge_cache.clear()
        edges = index.trace_edge_window("REQ", "RTL-FILE", 350, 350, "proposed", "SPEC-FILE", 1, 1)
        self.assertEqual(len(edges), 9)
        grouped = index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "proposed",
                                          "SPEC-FILE", 1, 1, grouped=True)
        self.assertTrue(grouped["overflow"])
        self.assertEqual(len(grouped["groups"][0]["sources"]), 8)
        self.assertEqual(len(grouped["groups"][0]["destinations"]), 1)
        # Excluding clipped endpoints must continue past the first bounded group.
        continued = index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "proposed",
            "SPEC-FILE", 1, 1, grouped=True,
            excluded_sources=[a["id"] for a in grouped["groups"][0]["sources"]],
            excluded_destinations=["RTL-349"])
        self.assertNotIn(continued["groups"][0]["sources"][0]["id"],
                         {a["id"] for a in grouped["groups"][0]["sources"]})
        self.assertEqual(continued["groups"][0]["destinations"][0]["id"], "RTL-350")
        with self.assertRaises(ValueError):
            index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "proposed",
                                    excluded_sources=[str(n) for n in range(33)])
        index.records["REQ"]["sourceAnchors"] = [a["id"] for a in sources[:3]]
        index.trace_edge_cache.clear()
        grouped = index.trace_edge_window("REQ", "RTL-FILE", 350, 351, "proposed",
                                          "SPEC-FILE", 1, 1, grouped=True)
        self.assertFalse(grouped["overflow"])
        self.assertEqual(len(grouped["groups"][0]["sources"]), 3)
        self.assertEqual(len(grouped["groups"][0]["destinations"]), 2)
        index.impact_links["REQ"] = [dict(id=f"T-{n}", relation="implemented_by",
            reviewState="proposed", anchors=[dict(anchorId=f"RTL-{n}")]) for n in range(4)]
        index.trace_edge_cache.clear()
        limited = index.trace_edge_window("REQ", "RTL-FILE", 1, 4, "proposed",
                                          grouped=True, direct_only=True)
        self.assertEqual(len(limited["groups"]), 3)
        self.assertTrue(limited["overflow"])

    def test_rtl_summary_and_authenticated_range_page(self):
        headers = {"Content-Type": "application/json", "Origin": self.base_url,
                   "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"}
        body = {"snapshotId": self.revision, "artifactId": "ART-RTL",
                "requirementIds": ["REQ-FIFO-003-A"], "summaryOnly": True}
        request = Request(self.base_url + "/api/v1/tasks/rtl/plan",
                          data=json.dumps(body).encode(), method="POST", headers=headers)
        with urlopen(request, timeout=10) as response:
            plan = json.load(response)["data"]
        self.assertGreater(plan["assignmentCount"], 0)
        self.assertNotIn("ranges", plan["assignments"][0])
        from jsonschema import Draft202012Validator
        api = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf8"))
        Draft202012Validator(api["components"]["schemas"]["RtlTaskPlan"]).validate(plan)
        path = f"/api/v1/tasks/rtl/plans/{plan['taskId']}?" + urlencode(
            {"snapshot": self.revision, "assignment": 0, "size": 1})
        with self.assertRaises(HTTPError) as denied:
            urlopen(self.base_url + path, timeout=5)
        self.assertEqual(denied.exception.code, 401)
        with urlopen(Request(self.base_url + path, headers=headers), timeout=5) as response:
            page = json.load(response)["data"]
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["items"][0]["artifactId"], "ART-RTL")

    def test_rtl_unprocessed_range_page(self):
        from unittest.mock import patch
        headers = {"Content-Type": "application/json", "Origin": self.base_url,
                   "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"}
        body = {"snapshotId": self.revision, "artifactId": "ART-RTL",
                "requirementIds": ["REQ-FIFO-003-A"], "summaryOnly": True}
        with patch.object(self.state, "task_providers", ()):
            request = Request(self.base_url + "/api/v1/tasks/rtl/plan",
                              data=json.dumps(body).encode(), method="POST", headers=headers)
            with urlopen(request, timeout=10) as response:
                plan = json.load(response)["data"]
        self.assertFalse(plan["canExecute"])
        self.assertGreater(plan["unprocessedRangeCount"], 0)
        path = f"/api/v1/tasks/rtl/plans/{plan['taskId']}?" + urlencode(
            {"snapshot": self.revision, "unprocessed": 1, "size": 1})
        with urlopen(Request(self.base_url + path, headers=headers), timeout=5) as response:
            page = json.load(response)["data"]
        self.assertEqual(page["total"], plan["unprocessedRangeCount"])
        self.assertEqual(page["items"][0]["artifactId"], "ART-RTL")

    def test_checkpoint_evidence_is_snapshot_bound(self):
        path = "/api/browse/" + self.revision + "/checkpoint-evidence/VP-FIFO-003-01?"
        data = self.get(path + urlencode({"checkpoint": "CP-01"}))
        self.assertEqual(data["state"], "not_run")
        self.assertEqual(data["currentCount"], 0)
        with self.assertRaises(HTTPError) as error:
            self.get(path + urlencode({"checkpoint": "CP-UNKNOWN"}))
        self.assertEqual(error.exception.code, 404)

    def test_global_source_search_http(self):
        query = dict(snapshot=self.revision, term="wr_accept", index=0, line=1, column=1,
                     searchId="0123456789abcdef0123456789abcdef")
        def read(values):
            request = Request(self.base_url + "/api/v1/global-source-search?" + urlencode(values),
                              headers={"X-SAEL-Session": self.state.token})
            with urlopen(request, timeout=5) as response:
                return json.loads(response.read())
        page = read(query)
        self.assertTrue(page["items"])
        self.assertTrue(page["file"]["hash"])
        with self.assertRaises(HTTPError) as error:
            read(dict(query, snapshot="0" * 64))
        self.assertEqual(error.exception.code, 409)

    def test_reverse_selection_shares_concurrent_build(self):
        index = self.model.browse
        entered, release = Event(), Event()
        original = index.selection_page
        def slow_selection(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("selection test")
            return original(*args, **kwargs)
        with patch.object(index, "selection_page", side_effect=slow_selection) as build, ThreadPoolExecutor(2) as pool:
            first = pool.submit(index.reverse_selection, "ART-RTL", 1, 1, 202, 1)
            try:
                self.assertTrue(entered.wait(5))
                second = pool.submit(index.reverse_selection, "ART-RTL", 1, 1, 202, 1)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5), second.result(timeout=5))
            self.assertEqual(build.call_count, 1)

    def test_reverse_selection_deduplicates_across_anchor_pages(self):
        index = self.model.browse
        coords = (1, 1, 200, 1)
        anchors = index.selection_page("ART-RTL", *coords, size=64)
        ids = [row["id"] for row in anchors["items"]]
        for start in range(64, anchors["total"], 64):
            ids.extend(row["id"] for row in index.selection_page("ART-RTL", *coords, start, 64)["items"])
        expected = sorted({owner for anchor in ids for owner in index.reverse(anchor)})
        self.assertTrue(expected)
        query = urlencode(dict(artifact="ART-RTL", first=1, column=1, last=200, endColumn=1, size=1))
        base = "/api/browse/" + self.revision + "/reverse-selection?" + query
        deadline = time.monotonic() + 10
        while True:
            with urlopen(self.base_url + base, timeout=5) as response:
                result = json.loads(response.read())
                if response.status == 200:
                    break
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.02)
        self.assertEqual(result["total"], len(expected))
        actual = result["items"][:]
        for start in range(1, len(expected)):
            actual.extend(self.get(base + "&start=" + str(start))["items"])
        self.assertEqual(actual, expected)
        self.assertEqual(self.get(base.replace("size=1", "size=100"))["items"], expected[:100])
        with index.reverse_lock:
            index.reverse_cache.clear()
        rebuilt = index.reverse_selection("ART-RTL", *coords, size=20)
        self.assertEqual(rebuilt["items"], expected[:20])
        self.assertEqual(rebuilt["total"], len(expected))

    def test_selection_page_http(self):
        base = "/api/browse/" + self.revision + "/selection-page?"
        params = dict(artifact="ART-RTL", first=26, column=3, last=26, endColumn=46)
        deadline = time.monotonic() + 10
        while True:
            with urlopen(self.base_url + base + urlencode(params), timeout=5) as response:
                page = json.loads(response.read())
                if response.status == 200:
                    break
                self.assertEqual(response.status, 202)
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.02)
        self.assertTrue(any(item["id"] == "ANC-RTL-WR-ACCEPT" for item in page["items"]))
        with self.assertRaises(HTTPError) as error:
            self.get(base + urlencode(dict(params, endColumn=3)))
        self.assertEqual(error.exception.code, 400)

    def test_display_range_windows_reuse_encoded_response(self):
        base = "/api/browse/" + self.revision + "/impact-ranges/REQ-FIFO-003-A?"
        params = dict(artifact="ART-RTL", first=2, last=180, columns=4001, format="f64le")
        index = self.model.browse
        with patch.object(index, "impact_ranges", wraps=index.impact_ranges) as build:
            results = []
            for query in (params, dict(reversed(list(params.items())))):
                with urlopen(self.base_url + base + urlencode(query), timeout=5) as response:
                    results.append(response.read())
            self.assertEqual(results[0], results[1])
            self.assertEqual(build.call_count, 1)

    def test_compact_display_ranges_match_full_response(self):
        base = "/api/browse/" + self.revision + "/impact-ranges/REQ-FIFO-003-A?"
        params = dict(artifact="ART-RTL", first=1, last=192, columns=4096)
        full = self.get(base + urlencode(params))
        packed = self.get(base + urlencode(dict(params, format="span4")))
        self.assertTrue(full)
        self.assertEqual(packed["format"], "span4")
        expected = []
        for anchor in full:
            span = anchor["snapshot"]["span"]
            expected.extend(span[key] for key in ("startLine", "startColumn", "endLine", "endColumn"))
        self.assertEqual(packed["spans"], expected)
        with urlopen(self.base_url + base + urlencode(dict(params, format="f64le")), timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "application/octet-stream")
            binary = response.read()
        self.assertEqual(list(struct.unpack("<" + "d" * len(expected), binary)), expected)
        with self.assertRaises(HTTPError) as error:
            self.get(base + urlencode(dict(params, format="unknown")))
        self.assertEqual(error.exception.code, 400)

    def test_source_search_cancel_before_start(self):
        artifact, source = next(iter(self.model.sources.items()))
        headers = {"X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes",
                   "Origin": self.base_url, "Content-Type": "application/json"}
        request = Request(self.base_url + "/api/v1/source-search/cancel",
                          data=json.dumps({"searchId": "a" * 32}).encode(), headers=headers)
        with urlopen(request, timeout=5) as response:
            self.assertTrue(json.load(response)["data"]["canceled"])
        def search(search_id):
            path = "/api/v1/source-search?" + urlencode(dict(
                artifact=artifact, hash=source.hash, term="module", searchId=search_id))
            return urlopen(Request(self.base_url + path, headers=headers), timeout=5)
        with self.assertRaises(HTTPError) as canceled:
            search("a" * 32)
        self.assertEqual(canceled.exception.code, 409)
        with self.assertRaises(HTTPError) as invalid:
            search("invalid")
        self.assertEqual(invalid.exception.code, 400)
        with search("b" * 32) as response:
            self.assertIn("items", json.load(response))

    def test_source_search_rejects_saturation_and_recovers(self):
        artifact, source = next(iter(self.model.sources.items()))
        path = "/api/v1/source-search?" + urlencode(
            dict(artifact=artifact, hash=source.hash, term="module"))
        request = Request(self.base_url + path, headers={"X-SAEL-Session": self.state.token})
        for _ in range(4):
            self.assertTrue(self.state.search_slots.acquire(blocking=False))
        try:
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=5)
            self.assertEqual(error.exception.code, 429)
        finally:
            for _ in range(4):
                self.state.search_slots.release()
        with urlopen(request, timeout=5) as response:
            self.assertIn("items", json.load(response))

    def test_sv_context_is_version_bound(self):
        artifact, source = next(iter(self.model.sources.items()))
        path = "/api/v1/sv-context?" + urlencode(dict(artifact=artifact, hash=source.hash, first=1))
        request = Request(self.base_url + path, headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(json.load(response), {"block": False, "string": False})
        stale = "/api/v1/sv-context?" + urlencode(dict(artifact=artifact, hash="0" * 64, first=1))
        with self.assertRaises(HTTPError) as error:
            urlopen(Request(self.base_url + stale, headers={"X-SAEL-Session": self.state.token}), timeout=5)
        self.assertEqual(error.exception.code, 409)

    def test_canceled_searches_do_not_leak_slots(self):
        artifact, source = next(iter(self.model.sources.items()))
        headers = {"X-SAEL-Session": self.state.token}
        for i in range(12):
            search_id = f"{i + 100:032x}"
            self.state.source_searches.cancel(search_id)
            if i % 2:
                path = "/api/v1/global-source-search?" + urlencode(dict(
                    snapshot=self.revision, term="module", index=0, line=1, column=1, searchId=search_id))
            else:
                path = "/api/v1/source-search?" + urlencode(dict(
                    artifact=artifact, hash=source.hash, term="module", searchId=search_id))
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(self.base_url + path, headers=headers), timeout=5)
            self.assertEqual(error.exception.code, 409)
        acquired = 0
        try:
            for _ in range(4):
                self.assertTrue(self.state.search_slots.acquire(timeout=2))
                acquired += 1
        finally:
            for _ in range(acquired):
                self.state.search_slots.release()

    def test_snapshot_hydration_reverse_matrix_and_source(self):
        with urlopen(self.base_url + "/requirement-search.mjs", timeout=5) as response:
            self.assertEqual(response.headers.get_content_type(), "text/javascript")
            self.assertIn(b"createRequirementSearch", response.read())
        snapshot = self.get("/api/snapshot")
        self.assertTrue(snapshot["windowed"])
        compact = next(row for row in snapshot["records"] if row["id"] == "REQ-FIFO-003-A")
        self.assertNotIn("acceptance", compact)

        prefix = "/api/browse/" + self.revision
        window = self.get(prefix + "/window/REQ-FIFO-003-A")
        requirement = next(row for row in window["records"] if row["id"] == "REQ-FIFO-003-A")
        self.assertTrue(requirement["acceptance"])
        component = next(row for row in window["records"] if row["id"] == "CMP-FIFO")
        self.assertEqual(component["typedComponent"]["rtlCheck"]["status"], "matched")
        anchor = requirement["sourceAnchors"][0]
        reverse = self.get(prefix + "/reverse/" + anchor)
        self.assertIn("REQ-FIFO-003-A", reverse)
        batch = self.get(prefix + "/reverse-batch?" + urlencode({"ids": anchor, "size": 1}))
        expected = self.model.browse.reverse(anchor)
        self.assertEqual(batch["total"], len(expected))
        self.assertEqual(batch["items"], expected[:1])
        if len(expected) > 1:
            next_page = self.get(prefix + "/reverse-batch?" + urlencode({"ids": anchor, "start": 1, "size": 1}))
            self.assertEqual(next_page["items"], expected[1:2])

        matrix = self.get(prefix + "/matrix?" + urlencode({"size": 3, "ticket": 17}))
        self.assertEqual(matrix["ticket"], 17)
        self.assertEqual(len(matrix["items"]), 3)
        self.assertNotIn("text", matrix["items"][0])

        artifact, source = next(iter(self.model.sources.items()))
        lines = self.get(f"/api/lines/{artifact}/{source.hash}/1")
        self.assertTrue(lines)

    def test_gzip_large_snapshot_payload_is_transparent_and_smaller(self):
        request = Request(self.base_url + "/api/snapshot", headers={"Accept-Encoding": "gzip"})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
            compressed = response.read()
        decoded = gzip.decompress(compressed)
        self.assertLess(len(compressed), len(decoded))
        self.assertEqual(json.loads(decoded)["snapshotId"], self.revision)

        request = Request(self.base_url + "/api/snapshot", headers={"Accept-Encoding": "gzip;q=0"})
        with urlopen(request, timeout=5) as response:
            self.assertIsNone(response.headers.get("Content-Encoding"))

    def test_rtl_task_plan_api_is_snapshot_bound_and_omits_source_text(self):
        body = json.dumps({"snapshotId": self.revision, "artifactId": "ART-RTL",
                           "requirementIds": ["REQ-FIFO-003-A"]}).encode()
        request = Request(self.base_url + "/api/v1/tasks/rtl/plan", data=body, method="POST",
                          headers={"Content-Type": "application/json", "Origin": self.base_url,
                                   "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"})
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
        plan = result["data"]
        self.assertEqual(result["snapshotId"], self.revision)
        self.assertEqual(plan["status"], "queued")
        self.assertTrue(plan["complete"])
        self.assertEqual(plan["assignments"][0]["providerId"], "LOCAL-MODEL")
        self.assertTrue(plan["assignments"][0]["executionAvailable"])
        self.assertTrue(plan["assignments"][0]["ranges"])
        self.assertFalse(plan["externalSendEnabled"])
        self.assertNotIn("text", result)
        self.assertNotIn("preamble", plan)
        execute = Request(self.base_url + "/api/v1/tasks/rtl/execute",
            data=json.dumps({"taskId": plan["taskId"], "snapshotId": self.revision}).encode(), method="POST",
            headers={"Content-Type": "application/json", "Origin": self.base_url,
                     "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"})
        with urlopen(execute, timeout=5) as response:
            queued = json.loads(response.read())["data"]
        self.assertIn(queued["state"], {"queued", "running", "completed"})
        job = None
        for _ in range(100):
            path = f"/api/v1/tasks/rtl/jobs/{queued['jobId']}?" + urlencode({"snapshot": self.revision})
            poll = Request(self.base_url + path, headers={"X-SAEL-Session": self.state.token})
            with urlopen(poll, timeout=5) as response:
                job = json.loads(response.read())["data"]
            if job["state"] in {"completed", "failed"}:
                break
            time.sleep(.02)
        self.assertEqual(job["state"], "completed", job)
        self.assertEqual(job["data"]["status"], "proposed")
        self.assertEqual(len(job["data"]["proposals"]), 1)
        self.assertEqual(job["data"]["proposals"][0]["lifecycle"], "draft")
        compact_path = f"/api/v1/tasks/rtl/jobs/{queued['jobId']}?" + urlencode(
            {"snapshot": self.revision, "compact": 1})
        with urlopen(Request(self.base_url + compact_path,
                             headers={"X-SAEL-Session": self.state.token}), timeout=5) as response:
            compact = json.load(response)["data"]
        self.assertEqual(compact["data"]["proposals"], job["data"]["proposals"])
        self.assertNotIn("unprocessedRanges", compact["data"])
        self.assertEqual(compact["data"]["unprocessedRangeCount"], len(job["data"]["unprocessedRanges"]))
        progress_path = f"/api/v1/tasks/rtl/jobs/{queued['jobId']}?" + urlencode(
            {"snapshot": self.revision, "progress": 1})
        with urlopen(Request(self.base_url + progress_path,
                             headers={"X-SAEL-Session": self.state.token}), timeout=5) as response:
            progress = json.load(response)["data"]
        self.assertEqual(progress["state"], "completed")
        self.assertNotIn("data", progress)
        self.assertGreater(progress["version"], 0)
        self.assertEqual(len(self.model.records), self.original_record_count)
        local_providers = self.state.task_providers
        self.state.task_providers = (ProviderSpec("ASTRA", "Astra-Large",
            frozenset({"propose_rtl_links"}), 2 * 1024 * 1024, frozenset({"internal"})),)
        try:
            remote = self.state.plan_rtl_task({"snapshotId": self.revision, "artifactId": "ART-RTL",
                "requirementIds": ["REQ-FIFO-003-A"], "externalAllowed": True})
        finally:
            self.state.task_providers = local_providers
        self.assertEqual(remote["status"], "needs_input")
        self.assertEqual(remote["assignments"], [])

    def test_rtl_task_plan_keeps_multiple_source_identity_for_cross_file_context(self):
        original = self.model.records["ART-RTL"]
        auxiliary = dict(original, id="ART-RTL-AUX", path="rtl/auxiliary.sv")
        self.model.records[auxiliary["id"]] = auxiliary
        self.model.sources[auxiliary["id"]] = self.model.sources["ART-RTL"]
        self.model.sv_indexes[auxiliary["id"]] = self.model.sv_indexes["ART-RTL"]
        try:
            body = json.dumps({"snapshotId": self.revision,
                "artifactIds": ["ART-RTL", "ART-RTL-AUX"],
                "requirementIds": ["REQ-FIFO-003-A"]}).encode()
            request = Request(self.base_url + "/api/v1/tasks/rtl/plan", data=body, method="POST",
                headers={"Content-Type": "application/json", "Origin": self.base_url,
                         "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"})
            with urlopen(request, timeout=10) as response:
                plan = json.loads(response.read())["data"]
            self.assertEqual(plan["artifactIds"], ["ART-RTL", "ART-RTL-AUX"])
            self.assertEqual(plan["strategy"], "multi_artifact_module_hybrid")
            self.assertEqual({item["artifactId"] for assignment in plan["assignments"]
                              for item in assignment["ranges"]}, {"ART-RTL", "ART-RTL-AUX"})
            task_entry = self.state.task_plans.pop(plan["taskId"])
            core, task, route, = task_entry
            preamble = json.loads(task.preamble)
            self.assertEqual([item["artifactId"] for item in preamble["sourceFiles"]],
                             ["ART-RTL", "ART-RTL-AUX"])
            assignment = next(item for item in route.assignments
                              if any(ref.artifact_id == "ART-RTL-AUX" for ref in item.slices))
            ast_node = next(item for item in core.sv_indexes["ART-RTL-AUX"].nodes
                            if item["locator"]["nodeKind"] == "ModuleDeclaration")
            ref = next(item for item in assignment.slices
                       if item.artifact_id == "ART-RTL-AUX"
                       and item.start_byte <= ast_node["startByte"]
                       and ast_node["endByte"] <= item.end_byte)
            def read_range(item):
                source = core.sources[item.artifact_id]
                with source.path.open("rb") as stream:
                    stream.seek(item.start_byte)
                    return stream.read(item.size_bytes)
            materialized = task_router.TaskRouter.materialize(task, route, assignment, read_range)
            requirement = core.records["REQ-FIFO-003-A"]
            response = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "templateVersion": "multi-file-test-v1",
                "generatedAt": "2026-12-16T09:00:00+09:00", "unresolved": [],
                "searchedArtifactIds": ["ART-RTL-AUX"], "proposals": [{
                    "requirementId": requirement["id"], "acceptanceId": requirement["acceptance"][0]["id"],
                    "relation": "implemented_by", "targetArtifactId": "ART-RTL-AUX",
                    "rangeId": ref.range_id, "span": ast_node["span"], "role": "module",
                    "rationale": "Exact module range from the second assigned source.",
                    "limitations": ["Review signal-level behavior."], "confidence": "candidate"}]}
            candidate = task_router.validate_rtl_response(core, task, route, assignment,
                                                          materialized, response)["proposals"][0]
            self.assertEqual(candidate["to"]["id"], "ART-RTL-AUX")
        finally:
            self.model.records.pop("ART-RTL-AUX", None)
            self.model.sources.pop("ART-RTL-AUX", None)
            self.model.sv_indexes.pop("ART-RTL-AUX", None)


if __name__ == "__main__":
    unittest.main()

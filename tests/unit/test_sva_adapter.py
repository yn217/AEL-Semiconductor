from pathlib import Path
import json
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import sva_adapter as sva
import serve
from source_index import open_source


class SvaTests(unittest.TestCase):
    def test_selected_module_uses_original_coordinates(self):
        import sv_adapter
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'large.sv'
            path.write_bytes('// 日本語\r\nmodule first; endmodule\r\n'
                             '/* 前 */ module second;\r\n'
                             'property p; @(posedge clk) req |-> ack; endproperty\r\n'
                             'a: assert property(p);\r\nendmodule\r\n'.encode('utf8'))
            source = open_source(path)
            units = sv_adapter.named_design_units(source)
            ordered = sorted(unit for group in units.values() for unit in group)
            model = SimpleNamespace(snapshot_id='test', sources={'SV': source},
                                    sv_named_units=lambda _art: (units, ordered))
            with patch.object(sva, 'MAX_BYTES', 120):
                with self.assertRaises(ValueError):
                    sva.inspect(source)
                result = sva.inspect_request(sva.ModuleRequest(model, 'SV', 4))
            self.assertEqual(result['scope']['name'], 'second')
            rows = {r['name']: r for r in result['items']}
            self.assertEqual(rows['a']['reference']['status'], 'local_declaration')
            span = rows['p']['components']['antecedent']['span']
            self.assertEqual(source.range_text(span['startLine'], span['startColumn'],
                                               span['endLine'], span['endColumn']), 'req')
            with self.assertRaises(ValueError):
                sva.inspect_request(sva.ModuleRequest(model, 'SV', 1))

    def test_selected_checker_and_package(self):
        import sv_adapter
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'checks.sv'
            path.write_text('package pkg;\nproperty p; x; endproperty\nendpackage\n'
                            'checker ck(input logic clk);\n'
                            'a: assert property (@(posedge clk) x);\nendchecker\n', encoding='utf8')
            source = open_source(path)
            units = sv_adapter.named_design_units(source)
            ordered = sorted(unit for group in units.values() for unit in group)
            model = SimpleNamespace(snapshot_id='test', sources={'SV': source},
                                    sv_named_units=lambda _art: (units, ordered))
            package = sva.inspect_request(sva.ModuleRequest(model, 'SV', 2))
            checker = sva.inspect_request(sva.ModuleRequest(model, 'SV', 5))
            self.assertEqual(package['scope']['kind'], 'package')
            self.assertEqual(package['items'][0]['scope'], 'pkg')
            self.assertEqual(checker['scope']['kind'], 'checker')
            self.assertEqual(checker['items'][0]['scope'], 'ck')

    def test_workbench_endpoint(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            state = serve.State(SimpleNamespace(project=project, task_cache=Path(tmp) / "jobs.sqlite"))
            model = state.refresh()
            artifact = next(aid for aid, source in model.sources.items() if source.path.name == "fifo_sva.sv")
            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            server.state, server.project = state, project
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/api/v1/sva/{model.snapshot_id}/{artifact}?search=a_full_reject"
                deadline = time.monotonic() + 10
                while True:
                    with urlopen(Request(url, headers={"X-SAEL-Session": state.token}), timeout=5) as response:
                        data = json.load(response)
                    if data["state"] == "ready":
                        break
                    self.assertEqual(data["state"], "running")
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.05)
                self.assertEqual(data["items"][0]["name"], "a_full_reject")
                scoped_url = url + '&line=4'
                while True:
                    with urlopen(Request(scoped_url, headers={"X-SAEL-Session": state.token}), timeout=5) as response:
                        scoped = json.load(response)
                    if scoped['state'] == 'ready':
                        break
                    self.assertEqual(scoped['state'], 'running')
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.05)
                self.assertEqual(scoped['scope']['name'], 'fifo_sva')
                self.assertEqual(scoped['items'][0]['name'], 'a_full_reject')
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_components_and_named_reference(self):
        source = open_source(ROOT / "tests/fixtures/sva_example.sv")
        result = sva.inspect(source)
        self.assertEqual(result["parseDiagnostics"], 0)
        rows = {r["name"]: r for r in result["items"]}
        prop = rows["p_ack"]["components"]
        self.assertEqual(prop["implication"], "|=>")
        self.assertEqual(prop["antecedent"]["text"], "req")
        self.assertEqual(prop["consequent"]["text"], "ack")
        self.assertIn("posedge clk", prop["clock"]["text"])
        self.assertIn("disable iff", prop["disable"]["text"])
        self.assertEqual(rows["a_ack"]["reference"]["status"], "local_declaration")
        public = sva.page(result, search="a_ack")["items"][0]
        self.assertEqual(public["referencedProperty"]["components"]["antecedent"]["text"], "req")
        self.assertEqual(public["referencedProperty"]["span"], rows["p_ack"]["span"])
        evidence = sva.anchor_evidence(result, rows["a_ack"]["span"])["items"][0]
        self.assertEqual(evidence["referencedProperty"]["name"], "p_ack")
        self.assertNotIn("referencedProperty", rows["a_same"])
        self.assertEqual(rows["a_same"]["components"]["implication"], "|->")
        self.assertTrue(rows["c_req"]["components"]["temporal"])
        span = prop["antecedent"]["span"]
        self.assertEqual(source.range_text(span["startLine"], span["startColumn"],
            span["endLine"], span["endColumn"]), "req")
        self.assertEqual(sva.page(result, search="a_ack")["total"], 1)

    def test_fifo_assertions(self):
        result = sva.inspect(open_source(ROOT / "examples/sync_fifo/verif/fifo_sva.sv"))
        self.assertEqual(result["parseDiagnostics"], 0)
        self.assertGreaterEqual(len(result["items"]), 14)
        self.assertTrue(any(r["components"].get("temporal") for r in result["items"]))


if __name__ == "__main__":
    unittest.main()

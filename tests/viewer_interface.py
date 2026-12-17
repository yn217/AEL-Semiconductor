"""Focused browser check for Component-to-RTL interface comparison states."""
import json
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

with tempfile.TemporaryDirectory() as folder:
    project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fifo")
    component_path = project / ".sael/model/CMP-FIFO.json"
    component = json.loads(component_path.read_text("utf8"))
    component["extensions"]["semiconductor"]["ports"][3]["dataType"]["widthExpr"] = "WIDTH + 1"
    component["extensions"]["semiconductor"].update(
        rtlTopModule="fifo_system", rtlInstancePath=["u_fifo"])
    component_path.write_text(json.dumps(component), encoding="utf8")
    top_source = """module fifo_system #(parameter int WIDTH=32, parameter int DEPTH=8) (
  input logic clk, rst_n, wr_en, rd_en,
  input logic [WIDTH-1:0] wr_data,
  output logic full, empty, wr_accept, rd_accept, rd_valid,
  output logic [WIDTH-1:0] rd_data
);
  sync_fifo #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_fifo (
    .clk(clk), .rst_n(rst_n), .wr_en(wr_en), .wr_data(wr_data), .rd_en(rd_en),
    .full(full), .empty(empty), .wr_accept(wr_accept), .rd_accept(rd_accept),
    .rd_valid(rd_valid), .rd_data(rd_data)
  );
  sync_fifo u_slice (.wr_data(wr_data[7:0]));
  sync_fifo u_concat (.wr_data({wr_data[7:4], wr_data[3:0]}));
endmodule
"""
    top_path = project / "rtl/fifo_top.sv"
    top_path.write_text(top_source, encoding="utf8")
    artifact = {"schemaVersion": 1, "id": "ART-FIFO-TOP", "title": "rtl/fifo_top.sv",
                "revision": 1, "lifecycle": "draft", "owner": "fixture", "kind": "Artifact",
                "artifactKind": "rtl", "path": "rtl/fifo_top.sv",
                "contentHash": sha256(top_path.read_bytes()).hexdigest(), "profiles": ["default"]}
    (project / ".sael/artifacts/ART-FIFO-TOP.json").write_text(json.dumps(artifact), encoding="utf8")
    project_path = project / "sael.project.yaml"
    config = json.loads(project_path.read_text("utf8"))
    config["profiles"][0]["topModules"] = ["fifo_system"]
    config["profiles"][0]["orderedSources"] = ["rtl/fifo_top.sv", "rtl/sync_fifo.sv",
                                               "verif/fifo_sva.sv"]
    project_path.write_text(json.dumps(config), encoding="utf8")

    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = project
        server.state = serve.State(server)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 860})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                card = page.locator("#interface details")
                expect(card).to_have_count(1)
                expect(card).to_have_attribute("open", "")
                expect(card).to_contain_text("差異あり")
                expect(card).to_contain_text("Instance u_fifo 接続一致")
                row = card.locator(".interface-row").filter(has_text="wr_data")
                expect(row).to_contain_text("width_mismatch")
                expect(row).to_contain_text("33")
                expect(row).to_contain_text("32")
                expect(row).to_contain_text("connected")
                graph = page.locator("#topology")
                expect(graph).to_contain_text("fifo_system")
                expect(graph).to_contain_text("u_fifo")
                expect(graph.locator("svg path")).to_have_count(1)
                graph.get_by_role("button", name="fifo_system の周辺階層").click()
                child = graph.locator(".hierarchy-explorer > details").filter(
                    has=page.locator("summary", has_text="u_fifo"))
                expect(child).to_have_count(1)
                child.locator("summary").click()
                binding = child.locator(".hierarchy-body > div").filter(has_text="wr_en = wr_en")
                expect(binding).to_have_count(1)
                binding.get_by_role("button", name="接続先").click()
                expect(binding).to_contain_text("u_fifo.wr_en")
                sliced = child.locator(".hierarchy-body > div").filter(has_text="wr_data = wr_data")
                sliced.get_by_role("button", name="接続先").click()
                expect(sliced).to_contain_text("u_slice.wr_data")
                expect(sliced.locator("svg")).to_have_count(1)
                slice_row = graph.locator(".hierarchy-explorer > details").filter(
                    has=page.locator("summary", has_text="u_slice"))
                slice_row.locator("summary").click()
                bit_binding = slice_row.locator(".hierarchy-body > div").filter(has_text="wr_data[7:0]")
                bit_binding.get_by_role("button", name="接続先").click()
                expect(bit_binding).to_contain_text("u_slice.wr_data")
                expect(bit_binding).to_contain_text("全幅との重なりは未確定")
                concat_row = graph.locator(".hierarchy-explorer > details").filter(
                    has=page.locator("summary", has_text="u_concat"))
                concat_row.locator("summary").click()
                concat_binding = concat_row.locator(".hierarchy-body > div").filter(has_text="wr_data = {")
                concat_binding.get_by_role("button", name="接続先").click()
                expect(concat_binding).to_contain_text("u_slice.wr_data")
                expect(concat_binding.locator(".signal-diagram svg")).to_have_count(1)
                child.get_by_role("button", name="sync_fifo のRTLを開く").click()
                expect(page.locator("#right-file")).to_contain_text("sync_fifo.sv")
                graph.locator('[data-topology-component="CMP-FIFO"]').click(timeout=4000)
                expect(page.locator("#rtl .row").first).to_be_visible()
                assert not errors, errors
                print("Width mismatch auto-expands with spec 33 / RTL 32")
                browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=2)

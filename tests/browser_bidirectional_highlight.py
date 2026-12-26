"""PRD-004: requirement -> spec/RTL highlight and RTL multi-line range -> requirement -> spec highlight on one fixture."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
sys.path.insert(0, str(Path(__file__).resolve().parent))
from viewer_helpers import show_candidate

SOURCE = ROOT / "examples/sync_fifo"
REQUIREMENT = "REQ-FIFO-005"
MULTI_LINE_SPEC_ANCHOR = "ANC-SPEC-005"
MULTI_LINE_SPEC = {74, 75}


def read(project, kind, name):
    return json.loads((project / ".sael" / kind / (name + ".json")).read_text("utf8"))


def lines_of(project, anchor_ids):
    result = set()
    for anchor_id in anchor_ids:
        span = read(project, "anchors", anchor_id)["snapshot"]["span"]
        result.update(range(span["startLine"], span["endLine"] + 1))
    return result


def expected(project):
    requirement = read(project, "requirements", REQUIREMENT)
    spec = lines_of(project, requirement["sourceAnchors"])
    rtl = set()
    for path in (project / ".sael/traces").glob("TR-*.json"):
        trace = json.loads(path.read_text("utf8"))
        if trace["from"]["id"] == REQUIREMENT and trace["to"]["id"] == "ART-RTL":
            rtl |= lines_of(project, (a["anchorId"] for a in trace["anchors"]))
    return spec, rtl


def make_fixture(folder):
    project = Path(folder) / "fifo"
    shutil.copytree(SOURCE, project, ignore=shutil.ignore_patterns(".sael-cache"))
    spec_lines = (SOURCE / "specs/fifo.md").read_text("utf8").split("\n")
    path = project / ".sael/anchors" / (MULTI_LINE_SPEC_ANCHOR + ".json")
    data = json.loads(path.read_text("utf8"))
    span = data["snapshot"]["span"]
    span["startLine"], span["endLine"] = min(MULTI_LINE_SPEC), max(MULTI_LINE_SPEC)
    text = spec_lines[span["startLine"] - 1] + "\n" + spec_lines[span["endLine"] - 1][:span["endColumn"] - 1]
    data["locator"]["textHash"] = hashlib.sha256(text.encode("utf8")).hexdigest()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    return project


def selected(page, pane):
    return set(map(int, page.eval_on_selector_all(
        f"#{pane} .selected[data-source-line]", "rows => rows.map(r => r.dataset.sourceLine)")))


def rendered(page, pane):
    return set(map(int, page.eval_on_selector_all(
        f"#{pane} [data-source-line]", "rows => rows.map(r => r.dataset.sourceLine)")))


def check(page, spec_lines, rtl_lines):
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    for pane, lines in (("spec", spec_lines), ("rtl", rtl_lines)):
        window = rendered(page, pane)
        assert selected(page, pane) == lines & window, (pane, selected(page, pane), lines & window)
        assert len(lines & window) >= min(len(lines), 5), (pane, "too few expected lines rendered", lines & window)


def main():
    with TemporaryDirectory() as folder:
        project = make_fixture(folder)
        spec_lines, rtl_lines = expected(project)
        assert spec_lines == MULTI_LINE_SPEC, spec_lines
        assert any(n + 1 in rtl_lines for n in rtl_lines), "fixture needs a multi-line RTL range"
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page(viewport={"width": 1600, "height": 1000})
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator(f'#jump option[value="{REQUIREMENT}"]').wait_for(state="attached", timeout=30000)
                        expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
                        page.locator("#jump").select_option(REQUIREMENT)
                        expect(page.locator("#jump")).to_have_value(REQUIREMENT)
                        show_candidate(page)
                        expect(page.locator("#spec .selected[data-source-line]").first).to_be_attached()
                        expect(page.locator("#rtl .selected[data-source-line]").first).to_be_attached()
                        check(page, spec_lines, rtl_lines)

                        page.locator("#jump").select_option("REQ-FIFO-001")
                        expect(page.locator("#jump")).to_have_value("REQ-FIFO-001")
                        assert selected(page, "spec") != spec_lines

                        inner = sorted(n for n in rtl_lines if n + 1 in rtl_lines)[0]
                        page.get_by_role("button", name="選択範囲の関連").click()
                        dialog = page.get_by_role("dialog", name="選択範囲の関連")
                        dialog.get_by_label("開始行").fill(str(inner))
                        dialog.get_by_label("終了行").fill(str(inner + 1))
                        dialog.get_by_label("終了列").fill("2")
                        dialog.get_by_role("button", name="関連を表示").click()
                        dialog.get_by_text("選択範囲全体の関連要求").click()
                        owner = dialog.locator("details div button", has_text=REQUIREMENT)
                        owner.wait_for(timeout=30000)
                        owner.click()
                        expect(page.locator("#jump")).to_have_value(REQUIREMENT)
                        show_candidate(page)
                        expect(page.locator("#spec .selected[data-source-line]").first).to_be_attached()
                        expect(page.locator("#rtl .selected[data-source-line]").first).to_be_attached()
                        check(page, spec_lines, rtl_lines)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()

"""DT-AT-08 CSV path: save picker, filter maintenance, cancel discard, and fallback in a browser."""
import csv
import io
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

SAVE_STUB = """
window.__csv = {chunks: [], closed: false, aborted: false, delay: 0};
window.showSaveFilePicker = async () => ({createWritable: async () => ({
  write: async chunk => {
    if (window.__csv.delay) await new Promise(r => setTimeout(r, window.__csv.delay));
    window.__csv.chunks.push(chunk);
  },
  close: async () => { window.__csv.closed = true; },
  abort: async () => { window.__csv.aborted = true; }
})});
"""
NO_SAVE_API = "window.showSaveFilePicker = undefined;"
COUNTS = re.compile(r"走査 (\d+) / (\d+) 行、出力 (\d+) 行")


def parse_csv(text):
    assert text.startswith("﻿"), "CSV must start with a UTF-8 BOM"
    return list(csv.reader(io.StringIO(text[1:])))


class DecisionCsvBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = TemporaryDirectory()
        project = Path(cls._folder.name) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        cls.server = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        cls.server.project = project
        cls.server.state = serve.State(cls.server)
        cls.server.state.refresh()
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(channel="msedge", headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.thread.join()
        cls._folder.cleanup()

    def open_dialog(self, init_script, light=False):
        context = self.browser.new_context(accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        page.add_init_script(init_script)
        page.goto(f"http://127.0.0.1:{self.server.server_port}/")
        if light:
            menu = page.locator('details:has(#theme)')
            menu.locator('summary').click()
            page.locator('#theme').click()
            if menu.evaluate('el => el.open'):
                menu.locator('summary').click()
        page.locator("details:has(#decision-preview-open) > summary").click()
        page.locator("#decision-preview-open").click()
        dialog = page.get_by_role("dialog", name="決定表の候補評価")
        expect(dialog.locator("tbody td button").first).to_be_visible(timeout=30000)
        return page, dialog

    def test_save_picker_writes_gap_rows_with_bom_and_header(self):
        page, dialog = self.open_dialog(SAVE_STUB)
        dialog.locator("[data-gaps-only]").check()
        expect(dialog.locator("[role=status]")).to_contain_text("走査", timeout=30000)
        dialog.locator("[data-export-csv]").click()
        status = dialog.locator("[role=status]")
        expect(status).to_contain_text("CSV を出力しました", timeout=60000)
        self.assertTrue(page.evaluate("window.__csv.closed"))
        self.assertFalse(page.evaluate("window.__csv.aborted"))
        rows = parse_csv("".join(page.evaluate("window.__csv.chunks")))
        self.assertEqual(rows[0][0], "caseId")
        self.assertEqual(rows[0][-1], "hasGap")
        self.assertTrue(all(row[-1] == "true" for row in rows[1:]))
        printed = COUNTS.search(status.inner_text())
        self.assertEqual(len(rows) - 1, int(printed.group(3)))

    def test_save_picker_keeps_axis_filter_in_export(self):
        page, dialog = self.open_dialog(SAVE_STUB)
        axis = dialog.locator("[data-axis]").input_value()
        dialog.locator("[data-axis]").select_option(axis)
        value = dialog.locator("#decision-values option").first.get_attribute("value")
        dialog.locator("[data-value]").fill(value)
        dialog.locator("[data-add]").click()
        expect(dialog.locator("[data-filters] button").first).to_contain_text(axis, timeout=30000)
        dialog.locator("[data-export-csv]").click()
        expect(dialog.locator("[role=status]")).to_contain_text("CSV を出力しました", timeout=60000)
        rows = parse_csv("".join(page.evaluate("window.__csv.chunks")))
        index = rows[0].index(axis)
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(row[index] == value for row in rows[1:]))

    def test_cancel_discards_output_and_reports_progress(self):
        page, dialog = self.open_dialog(SAVE_STUB)
        page.evaluate("window.__csv.delay = 1500")
        dialog.locator("[data-export-csv]").click()
        cancel = dialog.locator("[data-cancel-csv]")
        expect(cancel).to_be_visible(timeout=30000)
        cancel.click()
        status = dialog.locator("[role=status]")
        expect(status).to_contain_text("中断", timeout=60000)
        expect(status).to_contain_text("出力は破棄しました", timeout=60000)
        self.assertTrue(page.evaluate("window.__csv.aborted"))
        self.assertFalse(page.evaluate("window.__csv.closed"))
        expect(dialog.locator("[data-export-csv]")).to_be_enabled()
        expect(cancel).to_be_hidden()

    def test_export_keeps_original_version_when_view_changes(self):
        from sael.core import decision_drafts

        model = self.server.state.versions[0]
        table, digest = decision_drafts.base(model)
        table['title'] += ' draft'
        decision_drafts.save(model, expected_snapshot=model.snapshot_id, expected_digest=digest,
                             expected_revision=0, table=table, reason='CSV version regression')
        stub = SAVE_STUB + """
          window.showSaveFilePicker = () => new Promise(resolve => {
            window.finishPicker = () => resolve({createWritable: async () => ({
              write: async chunk => window.__csv.chunks.push(chunk),
              close: async () => { window.__csv.closed = true; }, abort: async () => {}
            })});
          });
        """
        for light, original_draft in ((False, False), (True, True)):
            page, dialog = self.open_dialog(stub, light=light)
            if original_draft:
                with page.expect_response(lambda r: '/api/v1/decision-preview?' in r.url and 'draft=' in r.url):
                    dialog.locator('[data-draft-view]').check()
                expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
            dialog.locator('[data-export-csv]').click()
            page.wait_for_function('typeof window.finishPicker === "function"')
            with page.expect_response(lambda r: '/api/v1/decision-preview?' in r.url and
                                      ('draft=' in r.url) != original_draft):
                dialog.locator('[data-draft-view]').set_checked(not original_draft)
            expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
            if os.environ.get('SAEL_CSV_EVIDENCE'):
                output = ROOT / 'evidence/browser/decision-csv-version'
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
            requests = []
            page.on('request', lambda r: requests.append(r.url) if '/api/v1/decision-preview?' in r.url else None)
            page.evaluate('window.finishPicker()')
            expect(dialog.locator('[role=status]')).to_contain_text('CSV を出力しました', timeout=60000)
            self.assertTrue(page.evaluate('() => window.__csv.closed'))
            self.assertTrue(requests)
            self.assertTrue(all(('draft=' in url) == original_draft for url in requests), requests)

    def test_fallback_without_save_api_downloads_at_most_200_rows(self):
        page, dialog = self.open_dialog(NO_SAVE_API)
        with page.expect_download(timeout=60000) as download_info:
            dialog.locator("[data-export-csv]").click()
        download = download_info.value
        self.assertEqual(download.suggested_filename, "decision-preview.csv")
        rows = parse_csv(Path(download.path()).read_text(encoding="utf-8"))
        status = dialog.locator("[role=status]")
        expect(status).to_contain_text("CSV を", timeout=60000)
        printed = COUNTS.search(status.inner_text())
        self.assertIsNotNone(printed, status.inner_text())
        scanned, total, output = (int(printed.group(i)) for i in (1, 2, 3))
        self.assertEqual(len(rows) - 1, output)
        self.assertLessEqual(output, 200)
        if output < total:
            self.assertEqual(output, 200)
            expect(status).to_contain_text("部分出力")
        else:
            self.assertEqual(scanned, total)
            expect(status).to_contain_text("CSV を出力しました")

    def collect_displayed(self, dialog):
        axes = dialog.locator("[data-axis] option").evaluate_all("options => options.map(o => o.value)")
        displayed, screen, pages = {}, {}, 0
        while True:
            rows = dialog.locator("tbody tr[data-case-id]").evaluate_all("""rows => rows.map(r =>
                [r.dataset.caseId, r.cells[1].textContent, ...Array.from(r.cells).slice(2).map(c => c.textContent)])""")
            self.assertTrue(rows)
            for row in rows:
                displayed[row[0]] = row[2:2 + len(axes)]
                screen[row[0]] = (row[1], row[2 + len(axes):])
            pages += 1
            nxt = dialog.locator("[data-next]")
            if nxt.is_disabled():
                break
            previous = rows[0][0]
            nxt.click()
            expect(dialog.locator("tbody tr[data-case-id]").first).not_to_have_attribute("data-case-id", previous)
            self.assertLess(pages, 100)
        return axes, displayed, screen, pages

    def assert_download_matches(self, page, dialog, axes, displayed, screen):
        with page.expect_download(timeout=60000) as download:
            dialog.locator("[data-export-csv]").click()
        records = parse_csv(Path(download.value.path()).read_text(encoding="utf-8"))
        header = records[0]
        exported = {row[0]: [row[header.index(axis)] for axis in axes] for row in records[1:]}
        self.assertEqual(len(records) - 1, len(displayed))
        self.assertEqual(exported, displayed)
        outputs = [name[:-len(":state")] for name in header if name.endswith(":state")]
        for row in records[1:]:
            state_text, cell_texts = screen[row[0]]
            self.assertEqual(row[header.index("rowState")], state_text)
            for output, text in zip(outputs, cell_texts):
                expectation = row[header.index(output + ":expectation")]
                if expectation[:1] == "'" and expectation[1:2] in ("=", "+", "-", "@", "\t", "\r"):
                    expectation = expectation[1:]
                self.assertTrue(text.endswith(expectation or "根拠なし"), (row[0], output, text, expectation))
                gap = row[header.index(output + ":gap")]
                if gap:
                    self.assertTrue(text.startswith(gap + " · "), (row[0], output, text, gap))

    def test_download_matches_multiple_displayed_pages(self):
        page, dialog = self.open_dialog(NO_SAVE_API)
        axes, displayed, screen, pages = self.collect_displayed(dialog)
        self.assertGreater(pages, 1)
        self.assert_download_matches(page, dialog, axes, displayed, screen)

    def test_download_matches_displayed_rows_with_search_and_gaps(self):
        page, dialog = self.open_dialog(NO_SAVE_API)
        term = dialog.locator("tbody tr[data-case-id]").first.locator("td").nth(2).inner_text()
        dialog.locator("[data-search]").fill(term)
        dialog.locator("[data-search-form] button[type=submit]").click()
        dialog.locator("[data-gaps-only]").check()
        expect(dialog.locator("[role=status]")).to_contain_text("走査", timeout=30000)
        axes, displayed, screen, _ = self.collect_displayed(dialog)
        self.assertTrue(displayed)
        self.assert_download_matches(page, dialog, axes, displayed, screen)

    def test_fetch_failure_discards_output_without_closing(self):
        page, dialog = self.open_dialog(SAVE_STUB)
        page.route("**/api/v1/decision-preview*", lambda route: route.fulfill(status=500, body="{}"))
        dialog.locator("[data-export-csv]").click()
        expect(dialog.locator("[role=status]")).to_contain_text("CSV 出力用の候補を取得できません", timeout=60000)
        self.assertTrue(page.evaluate("window.__csv.aborted"))
        self.assertFalse(page.evaluate("window.__csv.closed"))
        self.assertEqual(page.evaluate("window.__csv.chunks.length"), 0)
        expect(dialog.locator("[data-export-csv]")).to_be_enabled()

    def test_fetch_failure_on_second_page_discards_partial_output(self):
        page, dialog = self.open_dialog(SAVE_STUB)
        calls = []

        def first_page_has_more(route):
            calls.append(route.request.url)
            if len(calls) == 1:
                response = route.fetch()
                body = response.json()
                body["next"] = "10"
                route.fulfill(response=response, json=body)
            else:
                route.fulfill(status=500, body="{}")

        page.route("**/api/v1/decision-preview*", first_page_has_more)
        dialog.locator("[data-export-csv]").click()
        expect(dialog.locator("[role=status]")).to_contain_text("CSV 出力用の候補を取得できません", timeout=60000)
        self.assertEqual(len(calls), 2)
        self.assertGreater(page.evaluate("window.__csv.chunks.length"), 0)
        self.assertTrue(page.evaluate("window.__csv.aborted"))
        self.assertFalse(page.evaluate("window.__csv.closed"))


if __name__ == "__main__":
    unittest.main()

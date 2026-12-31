"""Compare the two Full FIFO matrix views with a pinned RTL interaction report."""
import argparse
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import serve
from run_fifo_interactions import ORACLE, RTL, UI, SPEC, RULES, BENCH, digest


def check_report(report, project):
    helper = ROOT / 'tests/build_verilator_fifo.py'
    paths = (ORACLE, project / 'analysis/interaction-preview.json', project / 'specs/fifo.md',
             RULES, BENCH, ROOT / 'tests/run_fifo_interactions.py', helper, project / 'rtl/sync_fifo.sv')
    # Use canonical repository keys while reading the copied project's bytes.
    original = (ORACLE, UI, SPEC, RULES, BENCH, ROOT / 'tests/run_fifo_interactions.py', helper, RTL)
    basis = {p.relative_to(ROOT).as_posix(): digest(copy) for p, copy in zip(original, paths)}
    if report.get('passed') is not True or report.get('inputSha256') != basis:
        raise ValueError('RTL report is failed or belongs to different inputs')
    oracle = json.loads(ORACLE.read_text(encoding='utf8'))
    if len(report['rows']) != 3 or not all(r['matches'] for r in report['rows']):
        raise ValueError('Incomplete RTL report')
    return oracle, {(r['caseId'], r['stepId']): r for r in report['rows']}


def check_case(case, reference, measured, dialog):
    assert case['id'] == reference['id']
    steps = {s['id']: s for s in case['steps']}
    assert len(steps) == len(reference['steps'])
    assert [r['kind'] for r in case['relations']] == [reference['relation']]
    edges = [steps[s['id']]['edge'] for s in reference['steps']]
    assert edges == list(range(len(edges))), edges
    expectations = {}
    for e in case['expectations']:
        key = (e['stepRef'], e['phase'], e['observable'])
        assert key not in expectations, key
        expectations[key] = e
    for step in reference['steps']:
        sid = step['id']
        assert steps[sid]['stimuli'] == {k: str(v) for k, v in step['input'].items()}
        result = measured[case['id'], sid]
        assert result['input'] == step['input']
        for phase in ('pre', 'sample', 'post'):
            for name, expected in step[phase].items():
                key = (sid, phase, 'write pointer' if name == 'write_pointer_changed' else name)
                entry = expectations[key]
                displayed = '保持' if name == 'write_pointer_changed' and expected == 0 else str(expected)
                assert entry['value'] == displayed, (key, entry['value'], displayed)
                assert result['observed'][phase][name] == expected, (key, result)
                cell = dialog.locator('.timing-grid [data-expectation="' + entry['id'] + '"]')
                expect(cell).to_have_count(1)
                expect(cell).to_have_attribute('data-step-ref', sid)
                expect(cell).to_have_attribute('data-phase', phase)
                expect(cell).to_have_attribute('data-observable', key[2])
                expect(cell).to_have_text(displayed)
                cell.click()
                expect(dialog.locator('[data-detail]')).to_contain_text(
                    entry['observable'] + ' · ' + phase + ' · ' + displayed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rtl-report', required=True, type=Path)
    args = parser.parse_args()
    report = json.loads(args.rtl_report.read_text(encoding='utf8'))
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        oracle, measured = check_report(report, project)
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        page.locator('details:has(#interaction-preview-open) > summary').click()
                        page.locator('#interaction-preview-open').click()
                        dialog = page.get_by_role('dialog', name='動作組合せ候補')
                        for ref in oracle['cases']:
                            tab = dialog.locator('[data-kind=' + ref['relation'] + ']')
                            tab.click()
                            expect(tab).to_have_attribute('aria-pressed', 'true')
                            pair = dialog.locator('[data-left=READ][data-right=WRITE]')
                            pair.click()
                            expect(pair).to_have_attribute('aria-pressed', 'true')
                            button = dialog.locator('[data-cases] button', has_text=ref['id'])
                            with page.expect_response(lambda r: 'interaction-preview' in r.url and 'case=' in r.url) as response:
                                button.click()
                            check_case(response.value.json()['case'], ref, measured, dialog)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print('PASS: Full same-edge and next-edge UI match independent spec and RTL observations')


if __name__ == '__main__':
    main()

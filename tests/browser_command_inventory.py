"""REM-003/C02: inspect the actual workbench command surfaces at responsive widths.

Run with: python tests/browser_command_inventory.py
"""
import json
import os
import sys
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    contract = json.loads((ROOT / "tests/contracts/workbench-command-inventory.json").read_text(encoding="utf-8"))
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
        server.project = ROOT / "examples/sync_fifo"
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(headless=True, executable_path=os.environ.get("CHROMIUM_EXECUTABLE"))
        try:
            page = browser.new_page(locale="ja-JP")
            for width in (1280, 1439, 1440, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('#jump option[value="REQ-FIFO-001"]').wait_for(state="attached")
                for light in (False, True):
                    page.evaluate("""light => {
                      if (document.body.classList.contains('light') !== light) document.getElementById('theme').click();
                    }""", light)
                    result = page.evaluate("""contract => {
                      const keys = Object.keys(contract)
                      const buttons = [...document.querySelectorAll('button')];
                      function key(b) {
                        if (b.id) return b.id;
                        const a = [...b.attributes].find(a => a.name.startsWith('data-'));
                        return a ? (a.value ? a.name + '=' + a.value : a.name) : 'text:' + b.textContent.trim().replace(/\\s+/g, ' ');
                      }
                      const counts = new Map();
                      for (const b of buttons) counts.set(key(b), (counts.get(key(b)) || 0) + 1);
                      const idCounts = new Map();
                      for (const b of buttons.filter(b => b.id)) idCounts.set(b.id, (idCounts.get(b.id) || 0) + 1);
                      const surfaceCounts = new Map();
                      for (const b of buttons.filter(b => !b.closest('dialog, [hidden]'))) {
                        const surface = b.closest('#work-guide, #work-mode, #work-commands, .pane-commands, .global-commands, #pane-switch');
                        if (!surface) continue;
                        const pane = b.closest('[data-mp-pane]')?.dataset.mpPane || '';
                        const section = b.closest('section');
                        const sectionIndex = section ? [...document.querySelectorAll('main section')].indexOf(section) : '';
                        const identity = (surface.id || surface.className) + ':' + pane + ':' + sectionIndex + ':' + key(b);
                        surfaceCounts.set(identity, (surfaceCounts.get(identity) || 0) + 1);
                      }
                      const misplaced = [];
                      for (const [id, entry] of Object.entries(contract)) {
                        if (!/^(menu|group):/.test(entry.destination) || id.startsWith('text:') || id.startsWith('data-')) continue;
                        const button = document.getElementById(id);
                        if (!button) continue; // reported by missing
                        let actual = null;
                        for (let node = button.parentElement; node; node = node.parentElement) {
                          if (node.matches('details[data-command-menu]')) {
                            actual = 'menu:' + node.querySelector(':scope > summary')?.textContent.trim(); break;
                          }
                          if (node.matches('.command-group[aria-label]')) {
                            actual = 'group:' + node.getAttribute('aria-label'); break;
                          }
                        }
                        if (actual !== entry.destination) misplaced.push([id, entry.destination, actual]);
                      }
                      return {missing: keys.filter(k => !counts.has(k)),
                        duplicate: keys.filter(k => (idCounts.get(k) || 0) > 1),
                        duplicateOnSurface: [...surfaceCounts].filter(([, count]) => count > 1),
                        misplaced,
                        guideNext: document.querySelectorAll('#work-guide [data-next]').length,
                        overflowOpen: document.getElementById('work-overflow').open};
                    }""", contract["static"])
                    assert not result["missing"], (width, light, result)
                    assert not result["duplicate"], (width, light, result)
                    assert not result["duplicateOnSurface"], (width, light, result)
                    assert not result["misplaced"], (width, light, result)
                    assert result["guideNext"] == 1, (width, light, result)
                    assert result["overflowOpen"] == (width > 1439), (width, light, result)
                    overflow = page.locator('#work-overflow > summary')
                    if width <= 1439:
                        overflow.focus()
                        page.keyboard.press('Enter')
                        assert page.locator('#work-overflow').evaluate('(el) => el.open')
                        page.keyboard.press('Escape')
                        assert not page.locator('#work-overflow').evaluate('(el) => el.open')
                        assert overflow.evaluate('(el) => document.activeElement === el')
                    else:
                        assert not overflow.is_visible()
                    menu = page.locator('.global-commands summary').filter(has_text="表示")
                    menu.click()
                    assert page.locator('#theme').is_visible(), (width, light)
                    page.keyboard.press("Escape")
            # Resizing must not hide a command that currently owns keyboard focus.
            page.locator('#relation-map').focus()
            page.set_viewport_size({"width": 1439, "height": 900})
            page.wait_for_function("() => document.querySelector('#work-overflow').open")
            assert page.locator('#relation-map').evaluate('(el) => document.activeElement === el')
            assert page.locator('#relation-map').is_visible()
            evidence = os.environ.get('SAEL_UI_EVIDENCE')
            if evidence:
                output = Path(evidence)
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / 'command-boundary-light.png'))
                page.locator('.global-commands summary').filter(has_text="表示").click()
                page.locator('#theme').click()
                if not page.locator('#work-overflow').evaluate('(el) => el.open'):
                    page.locator('#work-overflow > summary').click()
                page.locator('#relation-map').focus()
                page.screenshot(path=str(output / 'command-boundary-dark.png'))
            print("REM-003: Chromium command inventory, themes and widths PASS")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()

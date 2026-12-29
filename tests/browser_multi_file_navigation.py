"""#135: navigate exact RTL ranges across two files in the real workbench."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser_compare_scroll import local_server
from multi_file_fixture import create_project, REQ


def main():
    with TemporaryDirectory() as folder:
        project = create_project(Path(folder) / 'project')
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 860})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url)
                try:
                    page.locator(f'#jump option[value="{REQ}"]').wait_for(state='attached', timeout=15000)
                except Exception:
                    print('Workbench startup:', errors, page.locator('body').inner_text()[:1200])
                    raise
                page.locator('#jump').select_option(REQ)
                page.locator('#right-kind').select_option('rtl')
                page.wait_for_function("""id => {
                    const links = document.querySelector('#links')
                    return links?.dataset.owner === id && links.querySelector('button[data-id]')
                }""", arg=REQ)
                for anchor, text in (
                    ('ANC-EXTRA-000', 'wire r000;'),
                    ('ANC-EXTRA-001', 'wire r001;'),
                    ('ANC-RTL-WR-PTR', 'wr_ptr <= next_ptr(wr_ptr);'),
                    ('ANC-EXTRA-000', 'wire r000;'),
                ):
                    visited = set()
                    for _ in range(10):
                        target = page.locator(f'#links button[data-id="{anchor}"]')
                        if target.count():
                            break
                        first = page.locator('#links button[data-id]').first.get_attribute('data-id')
                        visited.add(first)
                        for direction in ('1', '-1'):
                            button = page.locator(f'#links [data-link-page="{direction}"]:not(:disabled)')
                            if button.count():
                                button.click()
                                page.wait_for_function("""first =>
                                    document.querySelector('#links button[data-id]')?.dataset.id !== first
                                """, arg=first)
                                new_first = page.locator('#links button[data-id]').first.get_attribute('data-id')
                                if new_first not in visited:
                                    break
                        else:
                            raise AssertionError(f'Range not reachable: {anchor}')
                    target.click()
                    expect(page.locator('#rtl mark')).to_have_text(text)
                    expect(page.locator('#jump')).to_have_value(REQ)
                assert not errors, errors
                print('#135: exact ranges survive RTL file switches')
            finally:
                browser.close()


if __name__ == '__main__':
    main()

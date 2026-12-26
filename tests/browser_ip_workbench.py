"""Focused Workbench trace check for one versioned IP fixture at a time."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server

CASES = {
    "axi_write_arbiter": ("REQ-AWA-001", "grant_valid = rst_n && (state == IDLE) && (s_awvalid != 2'b00);"),
    "l2_mshr": ("REQ-MSHR-001", "if (st[e] != 2'd0 && line[e] == req_line) begin"),
    "noc_credit": ("REQ-NOC-001", "if (!rst_n) credit <= CR_W'(C);"),
}


def check(name):
    root = Path(__file__).resolve().parents[1] / "examples" / name
    requirement, expression = CASES[name]
    with local_server(root) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 860})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator(f'#jump option[value="{requirement}"]').wait_for(state="attached")
            snapshot = page.request.get(url + "api/snapshot").json()
            assert snapshot["snapshotId"] and snapshot["profileId"] == "default"
            page.locator("#jump").select_option(requirement)
            expect(page.locator("#status")).to_contain_text(requirement)
            links = page.locator("#links button[data-id]")
            expect(links.first).to_be_visible()
            links.first.click()
            expect(page.locator("#rtl mark").first).to_have_text(expression)
            expect(page.locator("#jump")).to_have_value(requirement)
            assert not errors, errors
        finally:
            browser.close()


def check_cross_file():
    root = Path(__file__).resolve().parents[1] / "examples" / "l2_mshr"
    with local_server(root) as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.goto(url)
            page.locator('#jump option[value="REQ-MSHR-002"]').wait_for(state="attached")
            page.locator("#jump").select_option("REQ-MSHR-002")
            for anchor, expression in (
                ("ANC-RTL-002-1", "if (st[e] == 2'd0) begin"),
                ("ANC-RTL-002-4", "line[e] <= req_line;"),
            ):
                page.locator(f'#links button[data-id="{anchor}"]').click()
                expect(page.locator("#rtl mark").first).to_have_text(expression)
                expect(page.locator("#jump")).to_have_value("REQ-MSHR-002")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", choices=[*CASES, "cross-file"], required=True)
    project = parser.parse_args().project
    if project == "cross-file":
        check_cross_file()
    else:
        check(project)
    print("Versioned IP Workbench trace check passed")

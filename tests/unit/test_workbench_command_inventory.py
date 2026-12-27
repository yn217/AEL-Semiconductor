"""REM-003 / C02: the command inventory lists destination, target and enable condition for every
Workbench command, and no unlisted or handler-less command is offered."""
import copy
import unittest

import workbench_command_inventory as inv

HTML, CONTRACT, JS = inv.load()


def errors_for(html=HTML, contract=CONTRACT, js=JS):
    return inv.check_inventory(html, contract, js)


class InventoryAgainstViewer(unittest.TestCase):
    def test_inventory_matches_viewer(self):
        self.assertEqual(errors_for(), [])

    def test_every_row_has_destination_target_condition(self):
        rows = inv.merged_rows(HTML, CONTRACT)
        self.assertGreater(len(rows), 60)
        for r in rows:
            for field in ("destination", "target", "condition", "surface"):
                self.assertTrue(r[field].strip(), f"{r['key']}: {field}")

    def test_moved_commands_have_menu_or_group_destination(self):
        by = {r["key"]: r for r in inv.merged_rows(HTML, CONTRACT)}
        self.assertEqual(by["theme"]["destination"], "menu:表示")
        self.assertEqual(by["swap"]["destination"], "group:比較")
        self.assertEqual(by["relation-map"]["destination"], "menu:その他の操作")
        self.assertEqual(by["pin"]["destination"], "pane-commands")
        self.assertEqual(by["source-format"]["destination"], "menu:仕様の表示")

    def test_hidden_and_disabled_defaults_are_recorded(self):
        by = {r["key"]: r for r in inv.merged_rows(HTML, CONTRACT)}
        self.assertEqual(by["decision-preview-open"]["initial"], "hidden")
        self.assertEqual(by["anchor-scroll-sync"]["initial"], "disabled")
        self.assertEqual(by["data-next"]["initial"], "disabled")

    def test_generated_markdown_is_current(self):
        text = inv.MARKDOWN_PATH.read_text(encoding="utf-8")
        self.assertEqual(text, inv.render_markdown(inv.merged_rows(HTML, CONTRACT)))


class InventoryDetectsViolations(unittest.TestCase):
    def test_unlisted_button_is_reported(self):
        html = HTML.replace("<button id=\"theme\">", "<button id=\"stub-feature\">☆ 未提供</button><button id=\"theme\">")
        self.assertTrue(any("stub-feature" in e and "unlisted" in e for e in errors_for(html=html)))

    def test_button_without_handler_is_reported(self):
        html = HTML.replace("<button id=\"theme\">", "<button id=\"zz-no-handler\">x</button><button id=\"theme\">")
        contract = copy.deepcopy(CONTRACT)
        contract["static"]["zz-no-handler"] = dict(contract["static"]["theme"])
        self.assertTrue(any("zz-no-handler" in e and "no handler" in e for e in errors_for(html=html, contract=contract)))

    def test_moved_button_destination_mismatch_is_reported(self):
        html = HTML.replace("<button id=\"relation-map\">", "<button id=\"relation-map\" data-x>")
        self.assertEqual([e for e in errors_for(html=html) if "relation-map" in e], [])
        moved = HTML.replace('<button id="theme">☼ ライト</button>', "").replace(
            '<summary>ツール</summary><div class="command-popup">',
            '<summary>ツール</summary><div class="command-popup"><button id="theme">☼ ライト</button>')
        self.assertTrue(any("theme" in e and "destination" in e for e in errors_for(html=moved)))

    def test_inventory_entry_without_button_is_reported(self):
        html = HTML.replace('<button id="swap" title="仕様とRTLの位置を交換">⇄ 交換</button>', "")
        self.assertTrue(any("swap" in e and "no button" in e for e in errors_for(html=html)))

    def test_missing_target_or_condition_is_reported(self):
        contract = copy.deepcopy(CONTRACT)
        contract["static"]["swap"]["target"] = " "
        contract["dynamic"][0]["condition"] = ""
        text = " ".join(errors_for(contract=contract))
        self.assertIn("swap: target missing", text)
        self.assertIn("検証計画: condition missing", text)

    def test_initial_state_mismatch_is_reported(self):
        html = HTML.replace('<button id="decision-preview-open" hidden>', '<button id="decision-preview-open">')
        self.assertTrue(any("decision-preview-open" in e and "initial" in e for e in errors_for(html=html)))

    def test_unclassified_surface_and_duplicate_key_are_reported(self):
        html = HTML.replace("<footer>", "<div class=\"unknown-area\"><button id=\"orphan\">o</button></div><footer>")
        self.assertTrue(any("orphan" in e and "outside any known" in e for e in errors_for(html=html)))
        dup = HTML.replace("<footer>", "<div id=\"work-commands\"><button id=\"swap\">s</button></div><footer>")
        self.assertTrue(any("duplicate static key swap" in e for e in errors_for(html=dup)))

    def test_dynamic_source_must_exist(self):
        contract = copy.deepcopy(CONTRACT)
        contract["dynamic"][0]["needle"] = "this text is not in the source"
        self.assertTrue(any("dynamic source/needle" in e for e in errors_for(contract=contract)))


if __name__ == "__main__":
    unittest.main()

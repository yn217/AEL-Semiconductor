import unittest

from browse import BrowseIndex


class ComponentCatalogTests(unittest.TestCase):
    def test_windowed_component_retains_only_navigation_fields(self):
        component = {
            "id": "CMP-A", "kind": "Component", "title": "A", "parent": "CMP-ROOT",
            "extensions": {"semiconductor": {
                "rtlArtifactId": "ART-A", "rtlModule": "fifo",
                "parameters": [{"id": "WIDTH", "default": 32}],
            }},
        }
        index = BrowseIndex([component])
        self.assertEqual(index.catalog, [{
            "id": "CMP-A", "kind": "Component", "title": "A", "parent": "CMP-ROOT",
            "extensions": {"semiconductor": {"rtlArtifactId": "ART-A", "rtlModule": "fifo"}},
        }])
        self.assertIn("parameters", component["extensions"]["semiconductor"])

    def test_generic_component_without_semiconductor_extension(self):
        index = BrowseIndex([{"id": "CMP-B", "kind": "Component", "title": "B"}])
        self.assertEqual(index.catalog[0]["extensions"]["semiconductor"], {})


if __name__ == "__main__":
    unittest.main()

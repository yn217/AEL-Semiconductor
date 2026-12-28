from types import SimpleNamespace
import unittest

from sael.ai.authoring_inventory import inventory_page, project_inventory


class Source:
    def __init__(self, lines, version):
        self.content = lines
        self.lines = len(lines)
        self.hash = version

    def read(self, first, count):
        return self.content[first - 1:first - 1 + count]


class ProjectInventoryTests(unittest.TestCase):
    def model(self):
        return SimpleNamespace(
            snapshot_id="S1", profile="P1", stale={"old"},
            records={
                "spec": dict(kind="Artifact", artifactKind="spec", profiles=["P1"]),
                "old": dict(kind="Artifact", artifactKind="spec", profiles=["P1"]),
                "other": dict(kind="Artifact", artifactKind="spec", profiles=["P2"]),
                "rtl": dict(kind="Artifact", artifactKind="rtl", profiles=["P1"]),
            },
            sources={"spec": Source(["# FIFO", "", "Read shall hold."], "v1")},
        )

    def test_profile_unavailable_and_version_binding(self):
        model = self.model()
        manifest = project_inventory(model)
        self.assertEqual(manifest["artifactRefs"], ["old", "spec"])
        self.assertEqual(manifest["unavailableArtifacts"], ["old"])
        self.assertFalse(manifest["complete"])
        model.sources["spec"].hash = "v2"
        self.assertNotEqual(manifest["inventoryDigest"], project_inventory(model)["inventoryDigest"])
        selected = project_inventory(model, ["other", "missing"])
        self.assertEqual(selected["unavailableArtifacts"], ["missing", "other"])

    def test_pages_preserve_denominator_and_reject_tampering(self):
        manifest = project_inventory(self.model(), ["spec"])
        first = inventory_page(manifest, limit=1)
        second = inventory_page(manifest, offset=first["next"], limit=200)
        self.assertEqual(first["units"] + second["units"], manifest["units"])
        self.assertEqual(first["total"], len(manifest["units"]))
        self.assertIsNone(second["next"])
        with self.assertRaises(ValueError):
            inventory_page(manifest, limit=201)
        manifest["sourceVersions"]["spec"] = "changed"
        with self.assertRaises(ValueError):
            inventory_page(manifest)


if __name__ == "__main__":
    unittest.main()

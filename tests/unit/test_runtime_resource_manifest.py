import unittest

from sael.project.resources import RESOURCE_ROOT
from sael.server.viewer_paths import CANONICAL_URLS
from sael.core.gui_acceptance_candidates import SOURCE


class RuntimeResourceManifestTest(unittest.TestCase):
    def test_served_viewer_and_acceptance_source_are_packaged(self):
        manifest = (RESOURCE_ROOT / 'MANIFEST.in').read_text(encoding='utf-8')
        included = {line[8:] for line in manifest.splitlines() if line.startswith('include ')}
        self.assertFalse({'viewer'+url for url in CANONICAL_URLS} - included)
        self.assertIn(SOURCE.relative_to(RESOURCE_ROOT).as_posix(), included)

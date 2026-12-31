import posixpath
import re
import unittest

from sael.project.resources import RESOURCE_ROOT
from sael.server.viewer_paths import resolve_static


class ViewerImportGraphTest(unittest.TestCase):
    def test_all_reachable_modules_are_served(self):
        pending = ['/app/app.js', '/app/bootstrap.js']
        seen = set()
        imports = re.compile(r'''(?:\bfrom\s*|\bimport\s*\(?\s*)["']([^"']+\.(?:mjs|js))["']''')
        while pending:
            url = pending.pop()
            if url in seen:
                continue
            seen.add(url)
            relative = resolve_static(url)
            self.assertIsNotNone(relative, f'Unserved module: {url}')
            path = RESOURCE_ROOT / 'viewer' / relative
            self.assertTrue(path.is_file(), f'Missing module: {url}')
            for ref in imports.findall(path.read_text(encoding='utf-8')):
                if ref.startswith('.'):
                    pending.append(posixpath.normpath(posixpath.join(posixpath.dirname(url), ref)))

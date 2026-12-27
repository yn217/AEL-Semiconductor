import unittest
from unittest.mock import patch

from sael.core.bundled_plugin_manifest_review import bundled_descriptors, review_bundled_manifests


class BundledManifestReviewTests(unittest.TestCase):
    def test_registration_and_rejections(self):
        with patch('subprocess.Popen', side_effect=AssertionError('runtime started')):
            report = review_bundled_manifests()
        rows = {r['fixture']: r for r in report['records']}
        self.assertTrue(rows['valid']['registered'])
        self.assertTrue(all(not r['registered'] for k, r in rows.items() if k != 'valid'))
        self.assertEqual(rows['duplicate']['validation']['errors'][0]['code'], 'DUPLICATE_ID_VERSION')
        self.assertEqual(rows['bad_id']['validation']['errors'][0]['code'], 'ID_INVALID')
        self.assertEqual(rows['bad_version']['validation']['errors'][0]['code'], 'VERSION_NOT_SEMVER')
        self.assertEqual(rows['unknown_capability']['validation']['unsupported'][0]['code'], 'CAPABILITY_UNKNOWN')
        self.assertEqual(rows['denied_permission']['validation']['errors'][0]['code'], 'PERMISSION_DENIED_BY_DEFAULT')
        self.assertEqual(rows['incompatible_sdk']['validation']['status'], 'Incompatible')
        self.assertEqual(report['providers']['cdc.detect'], ['ael.analyzer.cdc@1.0.0'])
        self.assertEqual(report['grantedPermissions'], [])
        self.assertFalse(report['runtimeStarted'])
        self.assertFalse(report['sourceWritten'])
        self.assertFalse(report['independentlyReviewed'])

    def test_host_compatibility_and_detached_fixtures(self):
        fixtures = bundled_descriptors()
        fixtures[0][1]['capabilities'].clear()
        self.assertTrue(bundled_descriptors()[0][1]['capabilities'])
        report = review_bundled_manifests('0.82.0')
        self.assertFalse(report['records'][0]['registered'])
        self.assertEqual(report['providers'], {})


if __name__ == '__main__':
    unittest.main()

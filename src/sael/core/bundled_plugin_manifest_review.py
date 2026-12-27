"""EXT-150 manifest-only review of bundled synthetic plugin descriptors.

The existing manifest validator and registry own the checks. No external
descriptor, executable, subprocess, permission grant or result is loaded.
"""
from copy import deepcopy
from hashlib import sha256
import json

from sael.core.plugin_manifest import Registry, READY

_BASE = {
    'manifestVersion': 1, 'id': 'ael.analyzer.cdc', 'name': 'Synthetic CDC Analyzer',
    'version': '1.0.0', 'sdkVersion': '1.0', 'aelCompatibility': '>=0.83.0',
    'runtime': {'type': 'process', 'protocol': 'json-rpc-2.0', 'entry': 'synthetic_cdc'},
    'capabilities': ['rtl.analyze', 'cdc.detect', 'diagnostic.publish'],
    'permissions': ['rtl.read', 'specification.read', 'graph.read', 'artifact.write'],
    'execution': {'incremental': True, 'parallel': True, 'deterministic': True,
                  'cancellable': True, 'timeoutMs': 120000},
}


def bundled_descriptors():
    """Return detached fixed fixtures, including deliberate invalid controls."""
    fixtures = [('valid', deepcopy(_BASE)), ('duplicate', deepcopy(_BASE))]
    for name, changes in (
            ('bad_id', {'id': 'CDC'}),
            ('bad_version', {'version': '1.0'}),
            ('unknown_capability', {'capabilities': ['timing.sta']}),
            ('denied_permission', {'permissions': ['network']}),
            ('incompatible_sdk', {'sdkVersion': '2.0'})):
        descriptor = deepcopy(_BASE)
        descriptor.update(changes)
        fixtures.append((name, descriptor))
    return fixtures


def review_bundled_manifests(host_version='0.83.0'):
    """Register only the fixed descriptors; return evidence without a live host."""
    registry = Registry(host_version)
    records = []
    for name, descriptor in bundled_descriptors():
        digest = sha256(json.dumps(descriptor, sort_keys=True, separators=(',', ':'),
                                   ensure_ascii=True).encode()).hexdigest()
        result = registry.register(descriptor)
        records.append(dict(fixture=name, manifestDigest=digest,
                            registered=result['status'] == READY, validation=result))
    capabilities = sorted({cap for row in registry.plugins() for cap in row['capabilities']})
    return dict(hostVersion=host_version, records=records,
        providers={cap: registry.providers(cap) for cap in capabilities},
        grantedPermissions=[], runtimeStarted=False, sourceWritten=False,
        state='manifest_review_only', independentlyReviewed=False)

"""Read-only comparison of explicitly scoped, local interface endpoint documents.

Documents are evidence candidates. Their declared identities are never treated as
authorization or approval of a cross-domain contract.
"""
import hashlib
import json
import math

from sael.core import interface_contract
from sael.core.gui_release_workbench import open_checked
from sael.source.model_loader import unique


def read_endpoint(root, path):
    if not isinstance(path, str) or not path.lower().endswith('.json'):
        raise ValueError('local JSON endpoint document required')
    with open_checked(root, path) as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('endpoint document exceeds size limit')
    def reject_constant(value):
        raise ValueError('non-finite JSON value: ' + value)
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            reject_constant(value)
        return number
    doc = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique, parse_constant=reject_constant,
                     parse_float=finite_float)
    if not isinstance(doc, dict) or not isinstance(doc.get('identity'), dict) or not isinstance(doc.get('endpoint'), dict):
        raise ValueError('identity and endpoint required')
    identity = doc['identity']
    fields = ('snapshotId', 'profileId', 'instanceId', 'domain')
    if any(not isinstance(identity.get(k), str) or not identity[k].strip() or len(identity[k]) > 256 for k in fields):
        raise ValueError('complete endpoint identity required')
    endpoint = dict(doc['endpoint'])
    if not isinstance(endpoint.get('id'), str) or not endpoint['id']:
        raise ValueError('endpoint ID required')
    for alias, key in (('baseSnapshotId', 'snapshotId'), ('profileId', 'profileId')):
        if alias in endpoint and endpoint[alias] != identity[key]:
            raise ValueError('endpoint identity conflicts with document')
    for key, expected in (('snapshot', identity['snapshotId']), ('profile', identity['profileId']),
                          ('instanceRef', identity['instanceId']), ('domain', identity['domain'])):
        if key in endpoint and endpoint[key] != expected:
            raise ValueError('endpoint identity conflicts with document')
        endpoint[key] = expected
    if 'domainRefs' in endpoint and endpoint['domainRefs'] != [identity['domain']]:
        raise ValueError('endpoint domain conflicts with document')
    endpoint['domainRefs'] = [identity['domain']]
    return {k: identity[k] for k in fields}, endpoint, hashlib.sha256(raw).hexdigest()


def compare(root, producer_path, consumer_path):
    pi, producer, ph = read_endpoint(root, producer_path)
    ci, consumer, ch = read_endpoint(root, consumer_path)
    # Separate IDs internally even when two IPs use the same local endpoint ID.
    p, c = dict(producer, id='producer'), dict(consumer, id='consumer')
    binding = dict(id='comparison', producerRef='producer', consumerRef='consumer')
    result = interface_contract.evaluate_binding(binding, [p, c])
    # Domain names are local to an instance and configuration. Neither equal
    # nor different names establish a crossing between independent scopes.
    # This candidate comparison has no reviewed crossing contract to resolve it.
    scope = ('snapshotId', 'profileId', 'instanceId')
    if any(pi[key] != ci[key] for key in scope):
        for finding in result['findings']:
            if finding['check'] == 'domain':
                finding.update(status='unknown', reason='cross_scope_domain_unconfirmed')
                finding.pop('crossingContractRequired', None)
        states = {finding['status'] for finding in result['findings']}
        result['status'] = 'mismatch' if 'mismatch' in states else 'unknown' if 'unknown' in states else 'ok'
    fields = ('direction', 'width', 'selection', 'slice', 'resetPolarity', 'resetKind',
              'protocolVersion', 'completion', 'accept', 'sourceAnchorRefs')
    def summary(identity, endpoint, digest):
        return dict(identity=identity, endpointId=endpoint['id'], digest=digest,
                    fields={key: endpoint[key] for key in fields if key in endpoint})
    return dict(producer=summary(pi, producer, ph), consumer=summary(ci, consumer, ch),
                findings=result['findings'], status=result['status'],
                authority='unreviewed-local-documents', approved=False)

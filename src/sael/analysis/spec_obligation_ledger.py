"""Scope-bound obligation proposals and explicit existing-obligation reconciliation.

This candidate ledger never writes or approves a VerificationObligation.
Source units and existing obligations must come from the caller's current catalog.
"""
from hashlib import sha256
import json

from .spec_completeness import KEY_FIELDS, target_key
from .spec_completeness_targets import scope_digest


def _key(fields):
    if not isinstance(fields, dict):
        raise ValueError('targetKey must be an object')
    for field, value in fields.items():
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(field + ' must be a nonempty string or null')
    return target_key(**fields)


def _refs(value, label):
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise ValueError(label + ' must be a list of nonempty references')
    return sorted(set(value))


def reconcile_obligations(scope, proposals, obligations, source_units):
    """Resolve only unique exact target keys within the frozen scope.

    Proposals contain targetKey, sourceAnchorRefs and optional expectedBehavior.
    Existing obligations contain id, targetKey, scopeDigest and lifecycle.
    source_units maps anchor IDs to {scopeDigest, origin, fetched}.
    A missing or unconfirmed specification anchor leaves a proposal open.
    """
    digest = scope_digest(scope)
    if not isinstance(proposals, list) or not isinstance(obligations, list) or not isinstance(source_units, dict):
        raise ValueError('invalid obligation ledger inputs')

    def scoped_key(fields):
        key = _key(fields)
        if key[KEY_FIELDS.index('profileId')] != scope['profileId']:
            raise ValueError('target profile differs from the scope')
        return key

    catalog = {}
    ids = set()
    for ob in obligations:
        if not isinstance(ob, dict) or not isinstance(ob.get('id'), str) or not ob['id'] or ob['id'] in ids:
            raise ValueError('obligations need unique ids')
        ids.add(ob['id'])
        if ob.get('scopeDigest') != digest or ob.get('lifecycle') == 'deprecated':
            continue
        if ob.get('lifecycle') not in ('draft', 'active', 'approved'):
            raise ValueError('invalid obligation lifecycle')
        catalog.setdefault(scoped_key(ob.get('targetKey')), []).append(ob['id'])
    result = {}
    for proposal in proposals:
        if not isinstance(proposal, dict) or proposal.get('scopeDigest') != digest:
            raise ValueError('proposal belongs to a different scope')
        key = scoped_key(proposal.get('targetKey'))
        anchors = _refs(proposal.get('sourceAnchorRefs', []), 'sourceAnchorRefs')
        expected = proposal.get('expectedBehavior')
        if expected is not None and (not isinstance(expected, str) or not expected.strip()):
            raise ValueError('expectedBehavior must be a nonempty string or null')
        encoded = json.dumps([digest, key], ensure_ascii=False, separators=(',', ':'))
        proposal_id = 'OP-' + sha256(encoded.encode('utf-8')).hexdigest()
        unresolved = [a for a in anchors if not (
            isinstance(source_units.get(a), dict) and source_units[a].get('scopeDigest') == digest
            and source_units[a].get('origin') == 'spec' and source_units[a].get('fetched') is True)]
        matches = sorted(catalog.get(key, []))
        state = ('needs_input' if not anchors or unresolved or expected is None else
                 'ambiguous' if len(matches) > 1 else 'linked' if matches else 'proposed')
        row = dict(proposalId=proposal_id, scopeDigest=digest, targetKey=dict(zip(KEY_FIELDS, key)),
                   sourceAnchorRefs=anchors, unresolvedAnchorRefs=unresolved, expectedBehavior=expected,
                   matchingObligationRefs=matches, state=state)
        if proposal_id in result and result[proposal_id] != row:
            raise ValueError('conflicting proposals for the same target key')
        result[proposal_id] = row
    return [result[k] for k in sorted(result)]

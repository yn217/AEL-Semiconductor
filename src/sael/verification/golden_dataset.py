"""SEC-030 golden dataset manifest checks and an independent FIFO truth-table oracle."""
import hashlib

GLD_KINDS = (
    'GLD-001 Source Document', 'GLD-002 Source Inventory', 'GLD-003 Atomic Requirement',
    'GLD-004 Condition', 'GLD-005 Expected Behavior', 'GLD-006 Exception', 'GLD-007 Priority',
    'GLD-008 Timing', 'GLD-009 State', 'GLD-010 Transition', 'GLD-011 Reference',
    'GLD-012 Evidence', 'GLD-013 Negative Decision', 'GLD-014 Combination', 'GLD-015 Sequence',
    'GLD-016 Specification Gap', 'GLD-017 Conflict', 'GLD-018 Ambiguity', 'GLD-019 Formal Model',
    'GLD-020 Verification Oracle')
LABELS = ('EXPLICIT', 'DERIVED', 'INFERRED_CANDIDATE', 'GAP', 'CONFLICT', 'AMBIGUOUS',
          'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNRESOLVED')
SPLITS = ('DEV', 'TUNING', 'HOLDOUT', 'REGRESSION')
IP_KINDS = ('FIFO', 'DMA', 'NoC', 'Cache', 'AXI', 'CSR', 'CDC', 'PowerControl', 'Interrupt',
            'MemoryController')
REQUIRED = ('datasetId', 'revision', 'caseId', 'familyId', 'split', 'ipKinds', 'difficulty',
            'sourceArtifactRef', 'sourceDigest', 'goldObligationSetRef', 'oracleRef',
            'reviewState', 'licenseRef')
FORBIDDEN_PUBLIC = ('goldObligationSetRef', 'oracleRef', 'knownFindingsRefs', 'assumptionRefs')
PUBLIC_FIELDS = frozenset(('datasetId', 'revision', 'caseId', 'familyId', 'split', 'ipKinds',
                           'difficulty', 'sourceArtifactRef', 'sourceDigest', 'licenseRef'))


def digest(data):
    return 'sha256-' + hashlib.sha256(data).hexdigest()


def validate_manifest(entries):
    errors = []
    families, case_ids = {}, set()
    for i, e in enumerate(entries):
        where = e.get('caseId', f'#{i}')
        if where in case_ids:
            errors.append(f'{where}: duplicate caseId')
        case_ids.add(where)
        errors += [f'{where}: missing {k}' for k in REQUIRED if not e.get(k)]
        if e.get('split') and e['split'] not in SPLITS:
            errors.append(f'{where}: bad split {e["split"]}')
        kinds = e.get('ipKinds', ())
        if not isinstance(kinds, (list, tuple)) or any(not isinstance(k, str) for k in kinds):
            errors.append(f'{where}: ipKinds must be a list of strings')
        else:
            errors += [f'{where}: bad ipKind {k}' for k in kinds if k not in IP_KINDS]
        if e.get('reviewState') == 'APPROVED':
            author, approver = e.get('author'), e.get('approver')
            if not all(isinstance(v, str) and v.strip() for v in (author, approver)):
                errors.append(f'{where}: approved entry needs author and approver')
            elif author.strip().casefold() == approver.strip().casefold():
                errors.append(f'{where}: author and approver must differ')
        if e.get('familyId') and e.get('split'):
            families.setdefault(e['familyId'], {}).setdefault(e['split'], []).append(where)
    for fam, by_split in families.items():
        main = {s for s in by_split if s != 'REGRESSION'}
        if len(main) > 1:
            errors.append(f'family {fam} spans splits {sorted(main)}')
    return errors


def public_package(entry):
    return {k: v for k, v in entry.items() if k in PUBLIC_FIELDS and
            (isinstance(v, str) or isinstance(v, list) and all(isinstance(x, str) for x in v))}


def check_public_package(package):
    return [f'non-public field: {k}' for k, v in package.items()
            if k not in PUBLIC_FIELDS or not (isinstance(v, str) or isinstance(v, list)
                                              and all(isinstance(x, str) for x in v))]


def can_view_holdout(entry, role):
    return entry.get('split') != 'HOLDOUT' or role == 'dataset_admin'


def fifo_write_oracle(reset_active, wr_req, full, read_accept):
    """Return (state, write_accepted). Only explicitly stated cases are DEFINED."""
    if reset_active and wr_req:
        return 'DEFINED', False
    if not reset_active and wr_req and not full:
        return 'DEFINED', True
    return 'UNDEFINED', None

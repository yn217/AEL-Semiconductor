"""Read captured Verilator Coverage-3 user counters with explicit bindings.

User counters may originate from generated assertion antecedents. They remain
observations until their semantic mapping is reviewed.
"""
import hashlib
import re

FORMAT = 'verilator-coverage-3'
COUNTER = re.compile(r"C '([^'\r\n]*)' ([0-9]{1,20})\s*")


def normalize(report, snapshot_id, profile_id):
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')
    raw = report.get('coverageText')
    if not isinstance(raw, str) or len(raw.encode('utf8')) > 8 * 1024 * 1024:
        raise ValueError('Invalid or oversized coverage data')
    lines = raw.splitlines()
    if not lines or lines[0].strip() != '# SystemC::Coverage-3':
        raise ValueError('Unsupported coverage header')
    for key in ('runId', 'definitionDigest', 'instanceRef'):
        if not isinstance(report.get(key), str) or not report[key].strip():
            raise ValueError(key + ' is required')
    bindings = report.get('bindings')
    if not isinstance(bindings, dict) or not bindings or any(
            not isinstance(k, str) or not k or not isinstance(v, str) or not v for k, v in bindings.items()):
        raise ValueError('Explicit native hierarchy to observation bindings are required')
    if len(set(bindings.values())) != len(bindings):
        raise ValueError('Duplicate observation binding')
    counters, ignored = {}, 0
    for line in lines[1:]:
        if not line.strip():
            continue
        match = COUNTER.fullmatch(line)
        if not match:
            raise ValueError('Malformed coverage counter')
        fields = {}
        for field in match[1].split('\x01'):
            if not field:
                continue
            key, sep, value = field.partition('\x02')
            if not sep or key in fields:
                raise ValueError('Malformed coverage metadata')
            fields[key] = value
        if not fields.get('page', '').startswith('v_user/'):
            ignored += 1
            continue
        hierarchy = fields.get('h')
        if not hierarchy or hierarchy in counters:
            raise ValueError('Missing or duplicate user counter hierarchy')
        counters[hierarchy] = int(match[2])
    observations = [dict(id=ref, nativeRef=native, hitCount=counters.get(native),
                         status='measured' if native in counters else 'not_collected')
                    for native, ref in sorted(bindings.items())]
    return dict(kind='coverage', sourceFormat=FORMAT, snapshotId=snapshot_id, profileId=profile_id,
                runId=report['runId'], tool=report.get('tool'), toolVersion=report.get('toolVersion'),
                sourceProvenance=report.get('provenance'), definitionDigest=report['definitionDigest'],
                instanceRef=report['instanceRef'], observations=observations, ignoredCounters=ignored,
                unboundCounters=len(set(counters) - set(bindings)),
                rawDigest=hashlib.sha256(raw.encode('utf8')).hexdigest(),
                provesProperty=False, verified=False, functionalCoverage=None)

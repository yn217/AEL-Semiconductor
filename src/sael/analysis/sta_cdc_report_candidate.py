"""Read-only spike for bounded, fixed STA/CDC text report subsets.

Fixtures are synthetic format examples, not vendor certification. No commands are executed.
STA context uses Startpoint, Endpoint, Path Group, Check Type, Launch Clock,
Capture Clock and a terminating slack line. Time unit, mode and corner come
from pinned metadata. CDC uses a Rule/Severity/Message line followed by Source,
Destination, Source Domain, Destination Domain, Crossing and optional waiver
fields. A reported waiver is never interpreted as a design fix or approval.
"""
import argparse
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import re

MAX_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 10000
MAX_LINES = 250000
SLACK = re.compile(r'^\s*slack\s+\((MET|VIOLATED)\)\s+(-?\d+(?:\.\d+)?)\s*$', re.I)
CDC = re.compile(r'^\s*Rule:\s*(\S+)\s+Severity:\s*(\S+)\s+Message:\s*(.+)$')
FIELD = re.compile(r'^\s*([A-Za-z ]+):\s*(\S.*?)\s*$')
STA_FIELDS = {'startpoint': 'startpoint', 'endpoint': 'endpoint', 'path group': 'pathGroup',
              'check type': 'checkType', 'path type': 'pathType', 'launch clock': 'launchClock',
              'capture clock': 'captureClock'}
CDC_FIELDS = {'source': 'source', 'destination': 'destination', 'source domain': 'sourceDomain',
              'destination domain': 'destinationDomain', 'crossing': 'crossing',
              'waiver': 'waiverId', 'waiver reason': 'waiverReason', 'waiver reviewer': 'waiverReviewer',
              'waiver expires': 'waiverExpires'}
NS_FACTORS = {unit: Decimal(factor) for unit, factor in
              [('s', '1000000000'), ('ms', '1000000'), ('us', '1000'), ('ns', '1'), ('ps', '0.001'), ('fs', '0.000001')]}


def _parse(raw, fmt, metadata):
    """Parse explicit record fields only. A new record never inherits prior fields.

    STA records begin at Startpoint and end at slack. CDC records begin at Rule
    and end at the next Rule, a blank line, or an unrecognized line. This is a
    fixed synthetic subset, not general vendor report support.
    """
    unit = metadata.get('timeUnit')
    if unit is not None and (not isinstance(unit, str) or unit not in NS_FACTORS):
        raise ValueError('Unsupported time unit')
    if any(metadata.get(k) is not None and not isinstance(metadata[k], str) for k in ('mode', 'corner')):
        raise ValueError('Invalid STA mode or corner')
    rows, unsupported, records, current = [], [], [], None
    sta = fmt == 'primetime-slack-subset'
    provenance = {key: metadata.get(key) for key in
                  ('sha256', 'snapshotId', 'profileId', 'conditionsDigest', 'tool', 'toolVersion', 'format')}

    def finish():
        nonlocal current
        if current is None:
            return
        if len(records) >= MAX_RECORDS:
            raise ValueError('Report exceeds 10,000 records')
        fields, lines, first, last = current['fields'], current['lines'], current['first'], current['last']
        if sta:
            keys = ('startpoint', 'endpoint', 'pathGroup', 'checkType', 'pathType', 'launchClock', 'captureClock', 'slack', 'slackStatus')
            record = {k: fields.get(k) for k in keys}
            record.update(timeUnit=unit, mode=metadata.get('mode'), corner=metadata.get('corner'))
            record['slackNs'] = None
            if unit and 'slack' in fields:
                with localcontext() as context:
                    context.prec = len(fields['slack']) + 16
                    record['slackNs'] = format(Decimal(fields['slack']) * NS_FACTORS[unit], 'f')
            required = ('startpoint', 'endpoint', 'pathGroup', 'checkType', 'launchClock', 'captureClock', 'slack')
            missing = [k for k in required if not fields.get(k)]
            if fields.get('checkType') not in ('setup', 'hold', 'recovery', 'removal'):
                if 'checkType' not in missing:
                    missing.append('recognizedCheckType')
            if unit and 'slack' in fields and ((Decimal(fields['slack']) < 0) != (fields['slackStatus'] == 'VIOLATED')):
                missing.append('consistentSlackStatus')
            for key in ('timeUnit', 'mode', 'corner'):
                if not record[key]:
                    missing.append(key)
        else:
            keys = ('rule', 'severity', 'message', 'source', 'destination', 'sourceDomain', 'destinationDomain', 'crossing')
            record = {k: fields.get(k) for k in keys}
            waiver_id = fields.get('waiverId')
            waiver = dict(id=None if waiver_id and waiver_id.lower() == 'none' else waiver_id,
                          reason=fields.get('waiverReason'), reviewer=fields.get('waiverReviewer'),
                          expires=fields.get('waiverExpires'),
                          state='none' if waiver_id and waiver_id.lower() == 'none' else 'reported' if waiver_id else 'unknown')
            record['waiver'] = waiver
            missing = [k for k in keys if not fields.get(k)]
            if waiver['state'] == 'unknown':
                missing.append('waiverState')
            elif waiver['state'] == 'none' and any(waiver[k] for k in ('reason', 'reviewer', 'expires')):
                missing.append('consistentWaiverState')
            elif waiver['state'] == 'reported':
                missing.extend('waiver' + k.title() for k in ('reason', 'reviewer', 'expires') if not waiver[k])
        record.update(startLine=first, endLine=last, fieldLines=lines, missingFields=missing, complete=not missing,
                      provenance=provenance, mappingState='unresolved')
        records.append(record)
        current = None

    def add(key, value, number):
        if len(value) > 4096:
            raise ValueError(f'Field too long at line {number}')
        if key in current['fields']:
            raise ValueError(f'Duplicate {key} at line {number}')
        current['fields'][key] = value
        current['lines'][key] = number
        current['last'] = number

    for number, line in enumerate(raw.decode('utf-8').splitlines(), 1):
        if number > MAX_LINES:
            raise ValueError('Report exceeds 250,000 lines')
        if not line.strip():
            if not sta:
                finish()
            continue
        match = (SLACK if sta else CDC).fullmatch(line)
        if match:
            if len(rows) >= MAX_RECORDS:
                raise ValueError('Report exceeds 10,000 records')
            rows.append(dict(line=number, fields=list(match.groups())))
            if sta:
                if current is None:
                    current = dict(fields={}, lines={}, first=number, last=number)
                add('slackStatus', match[1].upper(), number)
                add('slack', match[2], number)
                finish()
            else:
                finish()
                current = dict(fields={}, lines={}, first=number, last=number)
                for key, value in zip(('rule', 'severity', 'message'), match.groups()):
                    add(key, value, number)
            continue
        field = FIELD.fullmatch(line)
        mapping = STA_FIELDS if sta else CDC_FIELDS
        key = field[1].strip().lower() if field else None
        if sta and key == 'startpoint':
            finish()
            current = dict(fields={}, lines={}, first=number, last=number)
        if current is not None and key in mapping:
            value = field[2]
            if key == 'check type':
                value = value.lower()
            add(mapping[key], value, number)
        else:
            unsupported.append(number)
            finish()
    finish()
    return rows, unsupported, records


def inspect(root, relative, metadata):
    root = Path(root).resolve()
    rel = Path(relative)
    path = root / rel
    if rel.is_absolute() or '..' in rel.parts or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError('report must be a local path within the allowed root')
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError('report missing or exceeds size limit')
    if not isinstance(metadata, dict) or not all(isinstance(metadata.get(k), str) and metadata[k]
            for k in ('tool', 'toolVersion', 'conditionsDigest', 'snapshotId', 'profileId', 'sha256', 'format')):
        raise ValueError('pinned tool, conditions and source metadata required')
    fmt = metadata['format']
    if fmt not in ('primetime-slack-subset', 'cdc-rule-subset'):
        raise ValueError('unsupported report format')
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != metadata['sha256']:
        raise ValueError('report digest mismatch')
    rows, unsupported, records = _parse(raw, fmt, metadata)
    return dict(metadata=metadata, source=relative, rows=rows, records=records, unsupportedLines=unsupported,
                status='partial' if unsupported or any(not r['complete'] for r in records) else 'parsed' if rows else 'unknown',
                executionVerified=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    parser.add_argument('relative')
    parser.add_argument('metadata')
    args = parser.parse_args()
    print(json.dumps(inspect(args.root, args.relative, json.loads(Path(args.metadata).read_text(encoding='utf-8'))),
                     ensure_ascii=False, indent=2))

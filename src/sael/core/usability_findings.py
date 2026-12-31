"""Task-level usability findings and retest traceability for GUI-028."""
import re

CATEGORIES = {'undiscoverable', 'misinterpretation', 'missing-information', 'density',
              'gaze-switching', 'reentry', 'operation-search', 'misoperation', 'feedback',
              'async-interference', 'recovery', 'performance'}
STEPS = {'start', 'select', 'compare', 'decide', 'save', 'confirm', 'next'}


def analyze_findings(rows, tasks, context, measurement_type):
    if not isinstance(rows, list) or len(rows) > 2000:
        raise ValueError('Invalid usability findings inventory')
    results, seen = [], set()
    for row in rows:
        fields = {'id', 'taskId', 'step', 'category', 'severity', 'reproduction', 'expected',
                  'actual', 'evidenceRef', 'improvement', 'retestCondition', 'retest'}
        if not isinstance(row, dict) or set(row) - fields:
            raise ValueError('Invalid usability finding fields')
        for key in ('id', 'taskId', 'evidenceRef'):
            if not isinstance(row.get(key), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}', row[key]):
                raise ValueError('Finding identifiers required')
        if (row['id'] in seen or row['taskId'] not in tasks or not isinstance(row.get('step'), str)
                or row['step'] not in STEPS or not isinstance(row.get('category'), str) or row['category'] not in CATEGORIES):
            raise ValueError('Duplicate or unknown finding target')
        if row.get('severity') not in ('critical', 'major', 'minor'):
            raise ValueError('Invalid finding severity')
        for key in ('reproduction', 'expected', 'actual', 'improvement', 'retestCondition'):
            value = row.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > 1024:
                raise ValueError('Finding description required: ' + key)
        seen.add(row['id'])
        retest = row.get('retest')
        status = 'RETEST_REQUIRED'
        if retest is not None:
            if (not isinstance(retest, dict) or set(retest) != {'guiBuild', 'result', 'evidenceDigest', 'reviewRef'}
                or retest.get('result') not in ('PASS', 'FAIL', 'BLOCKED')
                or not isinstance(retest.get('guiBuild'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}', retest['guiBuild'])
                or not isinstance(retest.get('evidenceDigest'), str) or not re.fullmatch(r'[a-f0-9]{64}', retest['evidenceDigest'])
                or not isinstance(retest.get('reviewRef'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}', retest['reviewRef'])):
                raise ValueError('Invalid finding retest evidence')
            if measurement_type == 'observed' and retest['guiBuild'] != context['guiBuild']:
                status = 'RETEST_REPORTED_' + retest['result']
        results.append(dict(row, status=status))
    return sorted(results, key=lambda r: (r['taskId'], r['step'], r['id']))

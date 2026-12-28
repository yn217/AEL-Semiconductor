"""Read-only import of explicitly bound fixed-format STA path slack.

The parser accepts the synthetic fixed subset in sta_cdc_report_candidate.
Bindings name exact path fields and slack lines in a pinned report. They never
turn path slack into WNS/TNS or assert that the tool ran successfully.
"""
import argparse
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import re

import evidence
import model_loader as loader
from sael.analysis.sta_cdc_report_candidate import _parse, MAX_BYTES

PATH_FIELDS = ('startpoint', 'endpoint', 'pathGroup', 'checkType', 'launchClock', 'captureClock')
METRICS = {kind: 'sta_' + kind + '_path_slack' for kind in ('setup', 'hold', 'recovery', 'removal')}


def normalize(model, template, artifact, request):
    """Return a candidate EvidenceRun and a provenance summary without writing files."""
    required = {'snapshotId', 'profileId', 'sha256', 'tool', 'toolVersion', 'format', 'timeUnit',
                'mode', 'corner', 'conditionsDigest', 'bindings'}
    if not isinstance(request, dict) or set(request) != required:
        raise ValueError('Explicit report metadata and path bindings are required')
    if (request['snapshotId'] != model.snapshot_id or request['profileId'] != model.profile
            or request['format'] != 'primetime-slack-subset' or not isinstance(request['conditionsDigest'], str)
            or not re.fullmatch(r'[a-f0-9]{64}', request['conditionsDigest'])
            or any(not isinstance(request[k], str) or not request[k].strip() for k in ('mode', 'corner'))):
        raise ValueError('Report context does not match the current snapshot or format')
    run = deepcopy(template) if isinstance(template, dict) else loader.read_object(Path(template))
    loader.validate(run)
    source = model.sources.get(artifact)
    if (run['kind'] != 'EvidenceRun' or run['profileId'] != model.profile or not source
            or artifact not in run['artifacts'] or artifact in model.stale
            or model.records[artifact]['artifactKind'] not in {'log', 'other'} or run.get('edaMeasurements')
            or request['sha256'] != source.hash
            or (request['tool'], request['toolVersion']) != (run['tool']['name'], run['tool']['version'])):
        raise ValueError('Use a current registered report and matching empty measurement template')
    with source.path.open('rb') as stream:
        source.check(stream)
        raw = stream.read(MAX_BYTES + 1)
        source.check(stream)
    if len(raw) > MAX_BYTES:
        raise ValueError('Report exceeds 16 MiB')
    _, unsupported, records = _parse(raw, request['format'], request)
    by_line = {r['fieldLines']['slack']: r for r in records if 'slack' in r['fieldLines']}
    bindings = request['bindings']
    if not isinstance(bindings, list) or not 1 <= len(bindings) <= 10000:
        raise ValueError('Select 1..10000 explicit path bindings')
    items, seen = [], set()
    for binding in bindings:
        if (not isinstance(binding, dict) or set(binding) != set(PATH_FIELDS) | {'slackLine', 'requirementId', 'scope', 'domain'}
                or type(binding['slackLine']) is not int or binding['slackLine'] in seen
                or any(not isinstance(binding[k], str) or not binding[k].strip()
                       for k in (*PATH_FIELDS, 'requirementId', 'scope', 'domain'))):
            raise ValueError('Invalid or duplicate path binding')
        line = binding['slackLine']
        seen.add(line)
        record = by_line.get(line)
        if not record or not record['complete'] or any(record[k] != binding[k] for k in PATH_FIELDS):
            raise ValueError('Path binding does not match a complete report record')
        value = Decimal(record['slackNs'])
        numeric = float(value)
        if Decimal(str(numeric)) != value:
            raise ValueError('Slack cannot round-trip as a JSON number')
        items.append(dict(id=f'STA-TXT-L{line:06d}', requirementId=binding['requirementId'], artifactId=artifact,
                          contentHash=source.hash, sourceLine=line, metric=METRICS[record['checkType']],
                          value=numeric, unit='ns', scope=binding['scope'], domain=binding['domain'],
                          mode=request['mode'], corner=request['corner'], conditionsDigest=request['conditionsDigest'],
                          method='measured'))
    run['edaMeasurements'] = items
    loader.validate(run)
    _, errors = evidence.validate_run(model, run, evidence.input_digests(model))
    if errors:
        raise ValueError('; '.join(message for _, message in errors))
    return run, dict(artifactId=artifact, contentHash=source.hash, format=request['format'],
                     conditionsDigest=request['conditionsDigest'], selected=len(items),
                     unselectedRecords=len(records) - len(items), unsupportedLines=unsupported,
                     executionVerified=False, approval=False, records=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('project', 'template', 'artifact', 'bindings', 'output', 'summary-output'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--profile')
    args = parser.parse_args()
    model = loader.load(args.project, args.profile)
    request = json.loads(Path(args.bindings).read_text(encoding='utf-8'))
    run, summary = normalize(model, args.template, args.artifact, request)
    for path, data in ((args.output, run), (args.summary_output, summary)):
        with Path(path).open('x', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')


if __name__ == '__main__':
    main()

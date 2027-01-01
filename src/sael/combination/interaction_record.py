"""Operation record of the pre/sample/post table for the synchronous FIFO cases.

The record lists what the registered table states per step and phase. It is not an RTL or
browser execution result, so rtlExecution and browserExecution stay not_run.
"""
import json
import os
from tempfile import NamedTemporaryFile
from interaction_preview import load_gap_interaction, _expectation_basis

PHASES = ('pre', 'sample', 'post')


def build_phase_record(model):
    _, cases, _, digest = load_gap_interaction(model)
    records = []
    for case_id in sorted(cases):
        case = cases[case_id]
        edges = {s['id']: s['edge'] for s in case['steps']}
        def cell(e):
            spec = e['expectation'] if case.get('kind') == 'InteractionCase' else e
            result = {'expectationId': e['id'], 'stepRef': e['stepRef'], 'edge': edges[e['stepRef']],
                      'phase': e['phase'], 'observable': e['observable'], 'value': spec.get('value'),
                      'sourceAnchorRefs': list(_expectation_basis(e))}
            if case.get('kind') == 'InteractionCase':
                result['expectation'] = spec
                result['observableRef'] = e.get('observableRef', e['observable'])
            return result
        cells = sorted((cell(e) for e in case['expectations']),
                       key=lambda c: (c['edge'], PHASES.index(c['phase']), c['expectationId']))
        records.append(dict(caseId=case_id, cells=cells))
    return dict(schemaVersion=1, scope='registered pre/sample/post table cells; nothing executed',
                previewDigest=digest, rtlExecution='not_run', browserExecution='not_run',
                cases=records)


def save_phase_record(record, path):
    if record.get('rtlExecution') != 'not_run' or record.get('browserExecution') != 'not_run':
        raise ValueError('Record must not claim an execution that did not happen')
    text = json.dumps(record, ensure_ascii=False, indent=2) + '\n'
    folder = os.path.dirname(os.path.abspath(path))
    with NamedTemporaryFile('w', encoding='utf8', newline='\n', dir=folder, delete=False) as handle:
        handle.write(text)
        temporary = handle.name
    os.replace(temporary, path)

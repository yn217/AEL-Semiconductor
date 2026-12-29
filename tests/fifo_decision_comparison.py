"""Validate the provenance and row values of a FIFO RTL decision report."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORACLE = json.loads((ROOT / "tests/contracts/fifo-decision-oracle.json").read_text(encoding="utf8"))


def rtl_rows(report, project):
    """Reject stale reports before comparing displayed values with measurements."""
    from run_fifo_decisions import input_digests
    if report.get('passed') is not True:
        raise ValueError('A successful RTL run is required')
    if not isinstance(report.get('tool'), str) or not report['tool'].startswith('Verilator '):
        raise ValueError('RTL simulator version is missing')
    if type(report.get('svaEnabled')) is not bool or report.get('inputSha256') != input_digests(report['svaEnabled']):
        raise ValueError('RTL runner input versions differ')
    baselines = [result for result in report.get('results', []) if result.get('mode') == 'baseline']
    if len(baselines) != 1:
        raise ValueError('Exactly one RTL baseline is required')
    baseline = baselines[0]
    rtl_source = (project / 'rtl/sync_fifo.sv').read_text(encoding='utf8')
    if (baseline.get('passed') is not True or type(baseline.get('exitCode')) is not int
            or baseline['exitCode'] != 0 or baseline.get('infrastructureFailure')
            or baseline.get('compiledRtlSha256') != sha256(rtl_source.encode('utf8')).hexdigest()
            or baseline.get('dataOrderAssessment', {}).get('status') != 'conformant'):
        raise ValueError('RTL baseline did not complete against the current source')
    observations = baseline.get('observations', [])
    if ([line for line in observations if line.startswith('ROW_PASS ')]
            != ['ROW_PASS ' + row['id'] for row in ORACLE['rows']]
            or any(line.startswith(('FAIL ', '%Error')) for line in observations)):
        raise ValueError('RTL baseline row checks are incomplete or failed')
    paths = {'examples/sync_fifo/specs/fifo.md': project / 'specs/fifo.md',
             'examples/sync_fifo/analysis/decision-table-preview.json': project / 'analysis/decision-table-preview.json',
             'examples/sync_fifo/rtl/sync_fifo.sv': project / 'rtl/sync_fifo.sv',
             'tests/contracts/fifo-decision-oracle.json': ROOT / 'tests/contracts/fifo-decision-oracle.json'}
    if report.get('decisionBasis') != {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}:
        raise ValueError('RTL report input versions differ')
    rows = report['decisionRows']
    measured = {row['id']: row for row in rows}
    if len(rows) != len(measured) or len(measured) != len(ORACLE['rows']):
        raise ValueError('Incomplete or duplicate RTL rows')
    for ref in ORACLE['rows']:
        row = measured.get(ref['id'])
        if not row or any(row[k] != ref[k] for k in ('input', 'expected', 'requirementRefs')):
            raise ValueError('RTL row basis differs: ' + ref['id'])
        if row['observed'] != ref['expected']:
            raise ValueError('RTL observation differs: ' + ref['id'])
    return measured

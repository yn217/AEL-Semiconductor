"""Read-only contract spike for #192. No production schema or RTL execution.

Run with python tests/contracts/check_soc_bridge_boundary.py. The separately
authored oracle pins the draft source and expected boundary assumptions.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import soc_eval_manifest
import soc_evaluation_fixture as fixture
import soc_bridge_ip_inspection

HERE = Path(__file__).resolve().parent
FIELDS = ('from', 'to', 'status', 'inputWidth', 'outputWidth', 'conversion', 'ordering', 'reset', 'credit')


def check(candidate, oracle):
    findings = []
    manifest_path = ROOT / 'examples/soc_eval/manifest.json'
    manifest = json.loads(manifest_path.read_text('utf8'))
    if (candidate.get('version') != 'bridge-candidate-1' or candidate.get('fixtureId') != manifest['fixtureId']
            or candidate.get('manifest') != 'examples/soc_eval/manifest.json'
            or candidate.get('contract') != oracle['source']):
        findings.append('candidate_identity')
    findings.extend(':'.join(map(str, f)) for f in soc_eval_manifest.check(manifest, ROOT))
    if manifest['artifactDigests'].get(oracle['source']) != oracle['sourceDigest']:
        findings.append('bridge_source_version')
    source = (ROOT / oracle['source']).read_text('utf8')
    statuses = fixture.bridge_statuses(source)
    seen = set()
    for row in candidate.get('boundaries', []):
        ident = row.get('id')
        if ident in seen:
            findings.append('duplicate_boundary:' + str(ident))
        seen.add(ident)
        if [row.get(k) for k in FIELDS] != oracle['expected'].get(ident):
            findings.append('boundary_mismatch:' + str(ident))
        status = statuses.get(ident, '')
        source_status = 'CONFLICT' if status.startswith('矛盾') else status
        if row.get('status') != source_status:
            findings.append('source_status_mismatch:' + str(ident))
    if seen != set(oracle['expected']):
        findings.append('boundary_set_mismatch')
    baseline = json.loads((ROOT / 'examples/soc_eval/mutations/baseline/contract.json').read_text('utf8'))
    bindings = {b['instanceRef']: b for b in baseline['ipBindings']}
    if {key: value['definitionRef'] for key, value in bindings.items()} != oracle['ipDefinitions']:
        findings.append('ip_binding_set')
    for binding in bindings.values():
        name = binding['definitionRef']
        path = f'examples/{name}/rtl/{name}.sv'
        if manifest['artifactDigests'].get(path) != binding.get('versionDigest'):
            findings.append('ip_version:' + name)
        spec = f'examples/{name}/specs/{name}.md'
        versions = [manifest['artifactDigests'].get(spec), manifest['artifactDigests'].get(path)]
        if versions != oracle['ipDigests'].get(name):
            findings.append('ip_oracle_version:' + name)
    declared_after = {r['resetRef']: r['after'] for r in baseline['domainRefs'] if r.get('after')}
    required = json.loads((ROOT / 'examples/soc_eval/mutations/baseline/required-reset-order.json').read_text('utf8'))['required']
    credit = json.loads((ROOT / 'examples/soc_eval/mutations/baseline/credit-events.json').read_text('utf8'))['totals']
    if candidate.get('resetPredecessors') != oracle['resetPredecessors'] or declared_after != required or required != oracle['resetPredecessors']:
        findings.append('reset_order_mismatch')
    if candidate.get('creditTotals') != oracle['creditTotals'] or credit != oracle['creditTotals']:
        findings.append('credit_total_mismatch')
    if candidate.get('executionStatus') != 'not_run' or manifest['executionStatus'] != 'not_run':
        findings.append('unbacked_execution')
    port_oracle_path = HERE / 'soc-eval-bridge-port-oracle.json'
    if soc_eval_manifest.digest(port_oracle_path) != oracle['portOracleDigest']:
        findings.append('port_oracle_version')
    port_inspection = soc_bridge_ip_inspection.check_ports(ROOT, json.loads(port_oracle_path.read_text('utf8')))
    findings.extend(port_inspection['findings'])
    return dict(status='invalid' if findings else 'candidate_checked', findings=findings,
                oracleId=oracle['oracleId'], rtlExecution='not_run', formalContract='not_adopted',
                ipBoundaryInspection=port_inspection,
                openItems=manifest['openItems'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, default=HERE / 'soc-eval-bridge-candidate.json')
    args = parser.parse_args()
    candidate = json.loads(args.candidate.read_text('utf8'))
    oracle = json.loads((HERE / 'soc-eval-bridge-oracle.json').read_text('utf8'))
    result = check(candidate, oracle)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] == 'invalid')


if __name__ == '__main__':
    sys.exit(main())

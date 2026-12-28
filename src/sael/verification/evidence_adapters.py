"""Separate read-only adapters for fixed Coverage and Formal reports (L07 / REM-038).

Each report is routed by its own `kind` to its own adapter and keeps its own provenance. Nothing is
executed or merged: results of different tools/profiles stay in separate entries, coverage hits never
become proof or PASS, and a report for another snapshot/profile or of an unknown kind is rejected.
The coverage report shape is a candidate (not an adopted schema).
"""
import hashlib
import json

from formal_report import UNCOUNTED_PROVENANCE, normalize_report as normalize_formal
from functional_coverage import aggregate
from .uvm_report import normalize_report as normalize_uvm

COVERAGE = 'coverage'
UNSUPPORTED = {
    COVERAGE: ['merge_across_runs', 'merge_across_definition_digests', 'tool_native_formats'],
    'formal': ['tool_native_formats', 'independent_proof_check'],
    'uvm': ['macro_expansion', 'checker_result', 'tool_native_log_formats'],
}
CLASSIFICATION = dict(product='normalizer_preview', referenceImplementation=False, independentAcceptance=False,
                      realToolData='not_run')


def normalize_coverage(report, snapshot_id, profile_id):
    if not isinstance(report, dict) or report.get('kind') != COVERAGE:
        raise ValueError('Not a coverage report')
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')
    bins, measurements = report.get('bins'), report.get('measurements')
    if not isinstance(bins, list) or not all(isinstance(b, dict) and isinstance(b.get('id'), str) for b in bins):
        raise ValueError('bins must be a list of objects with an id')
    if not isinstance(measurements, list) or not all(isinstance(m, dict) for m in measurements):
        raise ValueError('measurements must be a list of objects')
    for name in ('definitionDigest', 'instanceRef'):
        if not isinstance(report.get(name), str) or not report[name]:
            raise ValueError(name + ' is required')
    provenance = report.get('provenance')
    countable = (isinstance(provenance, str) and bool(provenance.strip())
                 and provenance.strip().lower() not in UNCOUNTED_PROVENANCE)
    kept, rejected = [], []
    for measurement in measurements:
        if (any(measurement.get(key) is not None and report.get(key) is not None
                and measurement[key] != report[key] for key in ('tool', 'toolVersion'))
                or measurement.get('profileId', profile_id) != profile_id):
            rejected.append(dict(binRef=measurement.get('binRef'), runId=measurement.get('runId'),
                                 reason='tool_or_profile_mismatch'))
        else:
            kept.append(measurement)
    result = aggregate(bins, kept, definition_digest=report['definitionDigest'],
                       instance_ref=report['instanceRef'], profile=profile_id,
                       tool_reported=report.get('toolReported'))
    result['rejectedMeasurements'].extend(rejected)
    return dict(kind=COVERAGE, snapshotId=snapshot_id, profileId=profile_id, tool=report.get('tool'),
                toolVersion=report.get('toolVersion'), provenance=COVERAGE, sourceProvenance=provenance,
                countable=countable, result=result,
                verified=False, provesProperty=False)  # coverage hits are not proof or PASS (FCOV-D05)


ADAPTERS = {COVERAGE: normalize_coverage, 'formal': normalize_formal, 'uvm': normalize_uvm}


def _record(kind, report):
    digest = hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return dict(inputDigest=digest, unsupported=list(UNSUPPORTED[kind]), classification=dict(CLASSIFICATION))


def register_reports(reports, snapshot_id, profile_id):
    """Route each report to the adapter for its kind; entries are never merged across tool/profile."""
    registered = {kind: [] for kind in ADAPTERS}
    rejected = []
    for index, report in enumerate(reports if isinstance(reports, list) else []):
        kind = report.get('kind') if isinstance(report, dict) else None
        adapter = ADAPTERS.get(kind)
        if adapter is None:
            rejected.append(dict(index=index, kind=kind, reason='unknown_report_kind'))
            continue
        try:
            entry = adapter(report, snapshot_id, profile_id)
            entry['record'] = _record(kind, report)
            registered[kind].append(entry)
        except ValueError as error:
            rejected.append(dict(index=index, kind=kind, reason=str(error)))
    return dict(snapshotId=snapshot_id, profileId=profile_id, registered=registered, rejected=rejected,
                merged=False)

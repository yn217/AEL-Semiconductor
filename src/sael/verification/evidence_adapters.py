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
from .uvm_report import TERMINAL_STATES
from .yosys_smtbmc_report import FORMAT as SMTBMC_FORMAT, normalize_bmc
from .verilator_coverage_report import FORMAT as VERILATOR_FORMAT, normalize as normalize_verilator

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
    if report.get('sourceFormat') is not None:
        if report['sourceFormat'] != VERILATOR_FORMAT:
            raise ValueError('Unsupported coverage source format')
        return normalize_verilator(report, snapshot_id, profile_id)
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
    countable = _countable(provenance)
    kept, rejected = [], []
    for measurement in measurements:
        if (not isinstance(measurement.get('binRef'), str) or not measurement['binRef']
                or measurement.get('status') is not None and not isinstance(measurement['status'], str)):
            raise ValueError('measurements need a binRef and a string status')
        if (any(key in measurement and measurement[key] != report.get(key)
                for key in ('tool', 'toolVersion', 'runId', 'sourceDigest', 'sourceArtifactId'))
                or measurement.get('profileId', profile_id) != profile_id
                or measurement.get('snapshotId', snapshot_id) != snapshot_id):
            rejected.append(dict(binRef=measurement.get('binRef'), runId=measurement.get('runId'),
                                 reason='tool_or_profile_mismatch'))
        else:
            eligible = countable and ('provenance' not in measurement or _countable(measurement['provenance']))
            kept.append(measurement if eligible else dict(measurement, provenance='synthetic'))
    result = aggregate(bins, kept, definition_digest=report['definitionDigest'],
                       instance_ref=report['instanceRef'], profile=profile_id, snapshot_id=snapshot_id,
                       tool_reported=report.get('toolReported'))
    result['rejectedMeasurements'].extend(rejected)
    return dict(kind=COVERAGE, snapshotId=snapshot_id, profileId=profile_id, tool=report.get('tool'),
                toolVersion=report.get('toolVersion'), provenance=COVERAGE, sourceProvenance=provenance,
                countable=countable, result=result,
                verified=False, provesProperty=False)  # coverage hits are not proof or PASS (FCOV-D05)


def normalize_formal_input(report, snapshot_id, profile_id):
    source_format = report.get('sourceFormat')
    if source_format is None:
        return normalize_formal(report, snapshot_id, profile_id)
    if source_format != SMTBMC_FORMAT:
        raise ValueError('Unsupported formal source format')
    return normalize_bmc(report, snapshot_id, profile_id)


ADAPTERS = {COVERAGE: normalize_coverage, 'formal': normalize_formal_input, 'uvm': normalize_uvm}


def _digest(report):
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _countable(provenance):
    return isinstance(provenance, str) and provenance.strip().lower() in {'tool', 'imported', 'local'}


def _binding(report, runs):
    """Only a current, uniquely identified run can bind a report to an artifact."""
    rid = report.get('runId')
    entries = (runs or {}).get(rid, []) if isinstance(rid, str) else []
    if not runs or not rid or len(entries) != 1 or not isinstance(entries[0], dict):
        return False
    run = entries[0]
    tool = run.get('tool') or {}
    aid = report.get('sourceArtifactId')
    digest = report.get('sourceDigest')
    return bool(run.get('state') == 'current' and run.get('profileId') == report.get('profileId')
                and isinstance(tool, dict) and isinstance(report.get('tool'), str) and report['tool'].strip()
                and isinstance(report.get('toolVersion'), str) and report['toolVersion'].strip()
                and (tool.get('name'), tool.get('version')) == (report['tool'], report['toolVersion'])
                and _countable(run.get('provenance')) and _countable(report.get('provenance'))
                and isinstance(aid, str) and isinstance(digest, str) and len(digest) == 64
                and (run.get('artifactHashes') or {}).get(aid) == digest)


def _record(kind, report, digest, run_id, runs):
    """Common evidence record shared by UVM, coverage and formal entries (target version, input, scope, EvidenceRun state)."""
    if runs is None:
        evidence_run = 'not_checked'
    elif run_id is None:
        evidence_run = 'no_run_id'
    elif not runs.get(run_id):
        evidence_run = 'no_evidence_run'
    elif len(runs[run_id]) > 1:
        evidence_run = 'ambiguous'
    else:
        item = runs[run_id][0]
        evidence_run = item.get('state', 'unknown') if isinstance(item, dict) else item
    unsupported = list(UNSUPPORTED[kind]) + ([] if run_id else ['dedup_without_run_id'])
    if kind == 'coverage' and report.get('sourceFormat') == VERILATOR_FORMAT:
        unsupported = [x for x in unsupported if x != 'tool_native_formats'] + ['functional_bin_semantics']
    if kind == 'formal' and report.get('sourceFormat') == SMTBMC_FORMAT:
        unsupported = [x for x in unsupported if x != 'tool_native_formats'] + ['other_native_formats', 'induction', 'cover']
    countable = _countable(report.get('provenance'))
    countable = countable and _binding(report, runs)
    if kind == 'uvm' and report.get('runState') not in TERMINAL_STATES:
        countable = False
    return dict(kind=kind, runRef=run_id, tool=report.get('tool'), toolVersion=report.get('toolVersion'),
                sourceProvenance=report.get('provenance'), countable=countable,
                inputDigest=digest, evidenceRun=evidence_run, unsupported=unsupported,
                classification=dict(CLASSIFICATION))


def register_reports(reports, snapshot_id, profile_id, runs=None):
    """Route each report to its kind's adapter, never merging across tool/profile.

    A report with the same runId and identical input digest is a duplicate and is skipped; a different
    digest under the same runId is rejected. Without a runId nothing is deduplicated. `runs` maps a
    runId to the states of the EvidenceRuns with that ID; it is only looked up, never changed.
    """
    registered = {kind: [] for kind in ADAPTERS}
    rejected, duplicates, seen = [], [], {}
    for index, report in enumerate(reports if isinstance(reports, list) else []):
        kind = report.get('kind') if isinstance(report, dict) else None
        adapter = ADAPTERS.get(kind) if isinstance(kind, str) else None
        if adapter is None:
            rejected.append(dict(index=index, kind=kind, reason='unknown_report_kind'))
            continue
        digest = _digest(report)
        run_id = report.get('runId') if isinstance(report.get('runId'), str) and report['runId'] else None
        key = (kind, run_id)
        if run_id is not None and key in seen:
            if seen[key] == digest:
                duplicates.append(dict(index=index, kind=kind, runId=run_id, inputDigest=digest))
            else:
                rejected.append(dict(index=index, kind=kind, reason='conflicting_content_for_run'))
            continue
        try:
            bound = _binding(report, runs)
            effective = report if bound else dict(report, provenance='synthetic')
            if kind == 'formal' and isinstance(effective.get('results'), list):
                effective = dict(effective, results=[
                    dict(item, provenance='synthetic') if isinstance(item, dict)
                    and 'provenance' in item and not _countable(item['provenance']) else item
                    for item in effective['results']])
            entry = adapter(effective, snapshot_id, profile_id)
            if not bound:
                entry['sourceProvenance'] = report.get('provenance')
        except ValueError as error:
            rejected.append(dict(index=index, kind=kind, reason=str(error)))
            continue
        if run_id is not None:
            seen[key] = digest
        entry['record'] = _record(kind, report, digest, run_id, runs)
        registered[kind].append(entry)
    return dict(snapshotId=snapshot_id, profileId=profile_id, registered=registered, rejected=rejected,
                duplicates=duplicates, merged=False)

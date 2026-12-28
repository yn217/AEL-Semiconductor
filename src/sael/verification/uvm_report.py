"""Read-only normalization of an already captured UVM simulation report.

The report envelope is a candidate contract. UVM severity counts describe the
log, and cannot establish that a checker compared the intended behavior.
"""
import re
from .uvm_messages import extract_messages

SEVERITIES = ('UVM_INFO', 'UVM_WARNING', 'UVM_ERROR', 'UVM_FATAL')
RUN_STATES = ('not_run', 'queued', 'running', 'completed', 'aborted', 'timeout', 'error')
TERMINAL_STATES = ('completed', 'aborted', 'timeout', 'error')
COUNT = re.compile(r'^\s*(UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL)\s*:\s*(\d{1,12})\s*$')


def summary_counts(log):
    if not isinstance(log, str) or len(log) > 8 * 1024 * 1024:
        raise ValueError('invalid or oversized UVM log')
    summaries, current = [], None
    for line in log.splitlines():
        if re.fullmatch(r'\s*-*\s*UVM Report Summary\s*-*\s*', line):
            current = {}
            summaries.append(current)
        elif current is not None:
            match = COUNT.fullmatch(line)
            if match:
                severity, count = match.groups()
                if severity in current:
                    raise ValueError('duplicate UVM severity count')
                current[severity] = int(count)
    if len(summaries) > 1:
        raise ValueError('multiple UVM report summaries require separate runs')
    if not summaries or set(summaries[0]) != set(SEVERITIES):
        return None
    return summaries[0]


def normalize_report(report, snapshot_id, profile_id):
    if not isinstance(report, dict) or report.get('kind') != 'uvm':
        raise ValueError('Not a UVM report')
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')
    if not isinstance(report.get('runId'), str) or not report['runId']:
        raise ValueError('runId is required')
    if report.get('runState') not in RUN_STATES:
        raise ValueError('invalid runState')
    counts = summary_counts(report.get('log', ''))
    parsed = extract_messages(report.get('log', ''))
    observed = parsed['observedCounts']
    diagnostics = ['observed_exceeds_summary:' + severity for severity in SEVERITIES
                   if counts is not None and observed[severity] > counts[severity]]
    if report['runState'] == 'not_run' and (counts is not None or parsed['messages']):
        diagnostics.append('log_present_for_not_run')
    has_error = any(observed[k] or counts is not None and counts[k] for k in ('UVM_ERROR', 'UVM_FATAL'))
    reported_error = True if has_error else False if counts is not None else None
    return dict(kind='uvm', snapshotId=snapshot_id, profileId=profile_id, runId=report['runId'],
                tool=report.get('tool'), toolVersion=report.get('toolVersion'),
                sourceProvenance=report.get('provenance'), runState=report['runState'],
                terminalRun=report['runState'] in TERMINAL_STATES,
                severityCounts=counts, reportedError=reported_error, diagnostics=diagnostics, **parsed,
                checkerResult='unknown', verified=False)

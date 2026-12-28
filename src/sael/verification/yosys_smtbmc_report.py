"""Read-only Yosys SMTBMC BMC log import. No solver is invoked.

The envelope supplies the reviewed scope, requested depth and run provenance.
Log text alone cannot identify a property, prove assumptions, or establish an
unbounded proof. Induction, cover and generated-trace modes are unsupported.
"""
import hashlib
import re

from .formal_report import normalize_report

FORMAT = 'yosys-smtbmc-bmc-v1'
PREFIX = r'\s*##\s+\d+:\d{2}:\d{2}\s+'
STATUS = re.compile(PREFIX + r'Status:\s*(PASSED|FAILED|UNKNOWN|TIMEOUT)\s*$')
CHECK = re.compile(PREFIX + r'Checking assertions in steps? (\d+)(?: to (\d+))?\.\.\s*$')
FAILED = re.compile(PREFIX + r'Assert failed(?:\s|:|$)')
OTHER_MODE = re.compile(r'(?:induction|checking cover|reached cover|generating trace)', re.I)


def normalize_bmc(report, snapshot_id, profile_id):
    if (report.get('snapshotId'), report.get('profileId')) != (snapshot_id, profile_id):
        raise ValueError('Report belongs to another snapshot or profile')
    if report.get('mode') != 'bmc':
        raise ValueError('Only explicitly identified BMC mode is supported')
    depth = report.get('depth')
    if type(depth) is not int or not 1 <= depth <= 1_000_000:
        raise ValueError('A positive requested BMC depth is required')
    for name in ('runId', 'taskRef', 'propertyRef'):
        if not isinstance(report.get(name), str) or not report[name].strip():
            raise ValueError(name + ' is required')
    log = report.get('log')
    if not isinstance(log, str) or len(log.encode('utf8')) > 8 * 1024 * 1024:
        raise ValueError('Invalid or oversized SMTBMC log')
    statuses, ranges, failed = [], [], False
    for line in log.splitlines():
        if re.match(PREFIX, line) and OTHER_MODE.search(line):
            raise ValueError('Log contains a non-BMC operation')
        status, check = STATUS.fullmatch(line), CHECK.fullmatch(line)
        if status:
            statuses.append(status[1])
        if check:
            start, end = int(check[1]), int(check[2] or check[1])
            if start > end or end >= depth:
                raise ValueError('Assertion check outside requested BMC depth')
            ranges.append((start, end))
        failed |= bool(FAILED.match(line))
    if len(statuses) > 1:
        raise ValueError('Multiple SMTBMC statuses require separate reports')
    raw = statuses[0] if statuses else None
    covered = []
    for start, end in sorted(ranges):
        if covered and start <= covered[-1][1] + 1:
            covered[-1][1] = max(end, covered[-1][1])
        else:
            covered.append([start, end])
    complete_checks = covered == [[0, depth-1]]
    # A terminal status without observed assertion checks cannot claim a result.
    status = ('bounded_pass' if raw == 'PASSED' and complete_checks and not failed else
              'falsified' if raw == 'FAILED' and ranges and failed else
              'timeout' if raw == 'TIMEOUT' else 'unknown')
    result = dict(taskRef=report['taskRef'], propertyRef=report['propertyRef'], toolStatus=status,
                  method='bmc', depth=depth, provenance=report.get('provenance'),
                  assumptions=report.get('assumptions'), vacuous=None, coverReached=None,
                  anchorRef=report.get('anchorRef'), codeRef=report.get('codeRef'))
    normalized = normalize_report(dict(kind='formal', snapshotId=snapshot_id, profileId=profile_id,
        runId=report['runId'], tool='yosys-smtbmc', toolVersion=report.get('toolVersion'),
        provenance=report.get('provenance'), results=[result]), snapshot_id, profile_id)
    normalized['nativeLog'] = dict(format=FORMAT, status=raw, assertionCheckRanges=covered,
        completeChecks=complete_checks,
        assertionFailureReported=failed, sha256=hashlib.sha256(log.encode('utf8')).hexdigest(),
        requestedDepth=depth, independentlyVerified=False)
    return normalized

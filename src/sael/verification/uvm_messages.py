"""Extract single-line standard UVM messages from an already captured log.

Unrecognized formats and continuation lines are not interpreted. Source
locations are reported as written and are never opened.
"""
import re

SEVERITIES = ('UVM_INFO', 'UVM_WARNING', 'UVM_ERROR', 'UVM_FATAL')
MESSAGE = re.compile(
    r'^\s*(UVM_INFO|UVM_WARNING|UVM_ERROR|UVM_FATAL)\s+'
    r'(?:(\S+)\(([0-9]{1,9})\)\s+)?@\s*([^:\r\n]+):\s*'
    r'(\S+)\s+\[([^\]\r\n]*)\]\s*(.*)$')


def extract_messages(log, limit=1000):
    """Return bounded message details and counts of recognized log headers."""
    if not isinstance(log, str) or len(log) > 8 * 1024 * 1024:
        raise ValueError('invalid or oversized UVM log')
    if type(limit) is not int or not 0 <= limit <= 1000:
        raise ValueError('invalid UVM message limit')
    counts = dict.fromkeys(SEVERITIES, 0)
    messages = []
    for line in log.splitlines():
        match = MESSAGE.fullmatch(line)
        if not match:
            continue
        severity, file, number, timestamp, component, report_id, text = match.groups()
        counts[severity] += 1
        if len(messages) < limit:
            messages.append(dict(severity=severity, source=dict(file=file, line=int(number)) if file else None,
                                 time=timestamp.strip(), component=component, reportId=report_id,
                                 message=text[:1024], messageTruncated=len(text) > 1024))
    return dict(messages=messages, observedCounts=counts, messagesTruncated=sum(counts.values()) > len(messages))

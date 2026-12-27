"""EXT-153 candidate probe for the existing review export; no publishing or approval."""
import csv
import io
import json

from sael.review import review_export


def check_fixed_export(json_text, csv_text):
    """Extend the existing ID/version reconciliation with duplicate detection."""
    data = json.loads(json_text)
    result = review_export.reconcile(json_text, csv_text)
    seen, duplicates = set(), set()
    for row in csv.DictReader(io.StringIO(csv_text, newline='')):
        kind = row.get('recordType')
        if kind == 'requirement':
            key = (kind, row.get('requirementId'))
        elif kind == 'trace':
            key = (kind, row.get('traceId'))
        elif kind == 'verification':
            key = (kind, row.get('requirementId'), row.get('obligationId'))
        elif kind == 'coverage':
            key = (kind, row.get('requirementId'), row.get('metric'))
        elif kind == 'unresolved':
            key = (kind, row.get('reasons'), row.get('requirementId') or row.get('traceId'))
        else:
            continue  # The existing reconciler reports unknown record types.
        if key in seen:
            duplicates.add(key)
        seen.add(key)
    if duplicates:
        result['differences']['duplicates'] = sorted(duplicates)
    result['match'] = not result['differences']
    result['scope'] = data['scope']
    result['snapshotId'] = data['snapshotId']
    return result

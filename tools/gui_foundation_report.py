"""Read-only evidence index for the provisional GUI-REVIEW-01 findings."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'tests/contracts/gui-foundation-review-source.json'
# References identify implementation surfaces, not proof of acceptance.
REFERENCES = {
    'GR01': ['viewer/components/workflow-navigator.mjs'],
    'GR02': ['src/sael/core/scoped_interface_compare.py', 'viewer/services/ip-perspective-view.mjs'],
    'GR03': ['src/sael/core/selection_context.py', 'viewer/state/selection-context.mjs'],
    'GR04': ['viewer/components/workflow-navigator.mjs', 'viewer/features/spec-rtl/review-draft-history.mjs'],
    'GR05': ['viewer/services/human-review.mjs'],
    'GR06': ['src/sael/core/selection_context.py', 'viewer/state/selection-context.mjs'],
    'GR07': ['src/sael/core/selection_context.py'],
    'GR08': ['src/sael/core/gui_release_workbench.py'],
    'GR09': ['viewer/styles/style.css'],
    'GR10': ['viewer/state/selection-context.mjs'],
    'GR11': ['viewer/state/selection-context.mjs'],
    'GR12': ['viewer/services/human-review.mjs'],
    'GR13': ['src/sael/core/selection_context.py'],
    'GR14': ['viewer/state/selection-context.mjs', 'src/sael/core/selection_context.py'],
    'GR15': ['viewer/components/gui-scenario-links.mjs', 'viewer/components/workflow-navigator.mjs'],
    'GR16': ['src/sael/core/selection_context.py'],
    'GR17': ['viewer/styles/style.css'],
    'GR18': ['tools/gui_quality_report.py', 'tests/contracts/gui-acceptance-obligations.json'],
}


def report(root=ROOT):
    source = (root / SOURCE).read_bytes()
    issue = json.loads(source.decode('utf-8-sig'))
    body = issue['body'].replace('\\n', '\n')
    findings = {}
    for line in body.splitlines():
        match = re.match(r'^\|(GR\d{2})\|([^|]+)\|([^|]+)\|([^|]+)\|', line)
        if match:
            ident, severity, targets, proposal = match.groups()
            refs = []
            for name in REFERENCES.get(ident, []):
                path = root / name
                refs.append(dict(path=name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()
                                 if path.is_file() else None))
            findings[ident] = dict(severity=severity, targets=targets, proposal=proposal,
                                   references=refs, acceptance='UNVERIFIED')
    if set(findings) != set(REFERENCES):
        raise ValueError('Foundation source and reference index differ')
    return dict(issue=issue['number'], sourceDigest=hashlib.sha256(source).hexdigest(),
                findings=findings, approved=False)


if __name__ == '__main__':
    print(json.dumps(report(), ensure_ascii=False, indent=2))

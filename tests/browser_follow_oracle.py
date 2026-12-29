"""Independent oracle for the generated scale fixture's displayed source ranges."""
import hashlib
from pathlib import Path

from workbench_scale import raw_records


def follow_oracle(project, count):
    """Read generated sidecars and source files, without using Core's link indexes."""
    project = Path(project)
    wanted = {f"REQ-SCALE-{i:06d}" for i in range(count)}
    requirements = {r['id']: r for r in raw_records(project, 'requirements') if r['id'] in wanted}
    traces = {r['id']: r for r in raw_records(project, 'traces') if r['from']['id'] in wanted}
    approved = {r['targetId'] for r in raw_records(project, 'reviews')
                if r.get('decision') == 'approved' and r.get('targetId') in traces}
    anchor_ids = {a for r in requirements.values() for a in r['sourceAnchors']}
    anchor_ids.update(ref['anchorId'] for t in traces.values() if t['id'] in approved for ref in t['anchors'])
    anchors = {a['id']: a for a in raw_records(project, 'anchors') if a['id'] in anchor_ids}
    artifacts = {a['id']: a['path'] for a in raw_records(project, 'artifacts')}
    wanted_lines = {}
    for anchor in anchors.values():
        span = anchor['snapshot']['span']
        if span['startLine'] != span['endLine']:
            raise ValueError('Scale oracle supports single-line ranges only')
        wanted_lines.setdefault(anchor['artifact'], set()).add(span['startLine'])
    lines = {}
    for artifact, numbers in wanted_lines.items():
        path = project / artifacts[artifact]
        with path.open(encoding='utf8') as stream:
            for number, line in enumerate(stream, 1):
                if number in numbers:
                    lines[artifact, number] = line.rstrip('\r\n')
                if number >= max(numbers):
                    break

    def project_anchor(anchor_id):
        anchor = anchors[anchor_id]
        span = anchor['snapshot']['span']
        line = lines[anchor['artifact'], span['startLine']]
        text = line[span['startColumn']-1:span['endColumn']-1]
        if hashlib.sha256(text.encode('utf8')).hexdigest() != anchor['locator']['textHash']:
            raise ValueError('Generated source range differs from its anchor: ' + anchor_id)
        return dict(artifact=anchor['artifact'], line=span['startLine'], text=text)

    result = {}
    for rid in sorted(wanted):
        if rid not in requirements:
            raise ValueError('Missing generated requirement: ' + rid)
        spec = requirements[rid]['sourceAnchors']
        rtl = [project_anchor(ref['anchorId']) for t in traces.values()
               if t['from']['id'] == rid and t['id'] in approved for ref in t['anchors']]
        if len(spec) != 1 or not rtl:
            raise ValueError('Missing approved generated ranges: ' + rid)
        result[rid] = dict(spec=project_anchor(spec[0]), rtl=rtl)
    return result

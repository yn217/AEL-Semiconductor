"""Create the L2 MSHR draft sidecar records from the checked-in sources.

Run only when intentionally regenerating the fixture. Existing named records
are overwritten. This script never edits RTL or specification sources.
SVA and directed-test links remain draft until independent review.
"""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SIDECAR = ROOT / '.sael'
FILES = {'ART-SPEC': ('spec', 'specs/l2_mshr.md'),
         'ART-RTL-TOP': ('rtl', 'rtl/l2_mshr.sv'),
         'ART-RTL-REQ': ('rtl', 'rtl/l2_mshr_req_ctrl.sv'),
         'ART-RTL-TBL': ('rtl', 'rtl/l2_mshr_table.sv'),
         'ART-RTL-REFILL': ('rtl', 'rtl/l2_mshr_refill_ctrl.sv'),
         'ART-RTL-RESP': ('rtl', 'rtl/l2_mshr_resp_ctrl.sv'),
         'ART-TEST': ('test', 'verif/l2_mshr_smoke_tb.sv'),
         'ART-SVA': ('sva', 'verif/l2_mshr_sva.sv'),
         'ART-DIRECTED': ('test', 'verif/l2_mshr_merge_boundaries_tb.sv')}

# requirement -> [(artifact, line-start fragment)]; ends at the line end.
RTL = {
    1: [('ART-RTL-REQ', "if (st[e] != 2'd0 && line[e] == req_line) begin")],
    2: [('ART-RTL-REQ', "if (st[e] == 2'd0) begin"),
        ('ART-RTL-REQ', 'wire can_alloc ='),
        ('ART-RTL-REQ', 'assign alloc ='),
        ('ART-RTL-TBL', 'line[e] <= req_line;')],
    3: [('ART-RTL-REQ', 'wire can_merge ='),
        ('ART-RTL-REQ', 'assign merge ='),
        ('ART-RTL-TBL', "nwait[e] <= nwait[e] + C_W'(1);")],
    4: [('ART-RTL-REFILL', 'cand[e] = st[e]'),
        ('ART-RTL-REFILL', 'assign sent ='),
        ('ART-RTL-REFILL', 'wire refill_ok ='),
        ('ART-RTL-REFILL', 'assign refill_violation ='),
        ('ART-RTL-TBL', "if (sent && sent_entry == E_W'(e)) is_sent[e] <= 1'b1;")],
    5: [('ART-RTL-TBL', 'data[e] <= refill_data;'),
        ('ART-RTL-TBL', "if (free && free_entry == E_W'(e)) st[e] <= 2'd0;"),
        ('ART-RTL-RESP', 'assign free ='),
        ('ART-RTL-TOP', 'assign resp_id =')],
    6: [('ART-RTL-TBL', "if (merge && req_entry == E_W'(e)) begin"),
        ('ART-RTL-TBL', "if (refill && refill_entry == E_W'(e)) begin"),
        ('ART-RTL-RESP', "if (st[e] == 2'd2 && !(free && cur == E_W'(e))) begin")],
    7: [('ART-RTL-TBL', "st <= '0;"),
        ('ART-RTL-RESP', "cur_valid <= 1'b0;"),
        ('ART-RTL-REFILL', "cur_valid <= 1'b0;")],
}
# verification pattern -> requirements (first is the obligation's requirement)
PATTERNS = {1: (1, 2), 2: (3,), 3: (3,), 4: (1,), 5: (4,), 6: (6,), 7: (5,), 8: (6,), 9: (3, 6), 10: (7,)}
VIEWPOINT = {1: 'RES', 2: 'FUNC', 3: 'BND', 4: 'FUNC', 5: 'SEQ', 6: 'CONC', 7: 'SEQ', 8: 'CONC', 9: 'CONC', 10: 'RST'}


def digest(data):
    return sha256(data).hexdigest()


def write(folder, record):
    path = SIDECAR / folder / (record['id'] + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def base(id, kind, title=None):
    return dict(schemaVersion=1, id=id, title=title or id, revision=1,
                lifecycle='draft', owner='fixture', kind=kind)


def coordinate(text, offset):
    return text.count('\n', 0, offset) + 1, offset - text.rfind('\n', 0, offset)


def main():
    texts = {id: (ROOT / path).read_text(encoding='utf8') for id, (_, path) in FILES.items()}
    hashes = {id: digest((ROOT / path).read_bytes()) for id, (_, path) in FILES.items()}
    for id, (kind, path) in FILES.items():
        write('artifacts', dict(base(id, 'Artifact', path), artifactKind=kind, path=path,
                                contentHash=hashes[id], profiles=['default']))

    def anchor(id, artifact, fragment):
        text = texts[artifact]
        if text.count(fragment) != 1:
            raise ValueError(f'{id}: fragment is not unique')
        offset = text.index(fragment)
        a, b = coordinate(text, offset), coordinate(text, offset + len(fragment))
        span = dict(startLine=a[0], startColumn=a[1], endLine=b[0], endColumn=b[1])
        write('anchors', dict(base(id, 'Anchor'), artifact=artifact, anchorKind='range',
                              locator=dict(type='range', textHash=digest(fragment.encode())),
                              snapshot=dict(contentHash=hashes[artifact], span=span)))
        return id

    spec = texts['ART-SPEC']
    for n in range(1, 8):
        suffix = f'{n:03d}'
        match = re.search(rf'^### REQ-MSHR-{suffix} ([^\n]+)\n([^\n]+)', spec, re.M)
        if not match:
            raise ValueError('missing requirement ' + suffix)
        req = 'REQ-MSHR-' + suffix
        source = anchor('ANC-SPEC-' + suffix, 'ART-SPEC', match.group())
        write('requirements', dict(base(req, 'Requirement', match.group(1)), authority='source_document',
            sourceAnchors=[source], parent=None, verificationScope='leaf', statement=match.group(2),
            applicability=dict(profiles=['default'], condition='N=4 WAITERS=2'),
            requiredRelations=['implemented_by', 'verified_by'],
            acceptance=[dict(id='AC-01', condition='仕様本文の条件', expected=match.group(2),
                timing='pre状態で判定しpost更新', observables=['仕様本文の信号'], exceptions=[])]))
        by_artifact = {}
        for i, (artifact, fragment) in enumerate(RTL[n]):
            text = texts[artifact]
            if text.count(fragment) != 1:
                raise ValueError(f'{req}: {fragment!r} is not unique in {artifact}')
            start = text.index(fragment)
            end = text.index('\n', start)
            aid = anchor(f'ANC-RTL-{suffix}-{i+1}', artifact, text[start:end])
            by_artifact.setdefault(artifact, []).append(aid)
        for artifact, ids in by_artifact.items():
            write('traces', dict(base(f'TR-RTL-{suffix}-{artifact[8:]}', 'Trace'), **{'from': dict(id=req)},
                relation='implemented_by', to=dict(id=artifact),
                anchors=[dict(anchorId=a, role='implementation', order=i) for i, a in enumerate(ids)],
                role='implementation', rationale='原文の対応範囲の候補。要求全体の充足は未承認。',
                scope=['default'], origin='manual'))

    for number, label in {4: 'a_mem_hold:', 5: 'a_resp_hold:', 7: 'a_reset_quiet:'}.items():
        text = texts['ART-SVA']
        start = text.index(label)
        end = text.index(';', start) + 1
        aid = anchor(f'ANC-SVA-{number:03d}', 'ART-SVA', text[start:end])
        write('traces', dict(base(f'TR-SVA-{number:03d}', 'Trace'),
            **{'from': dict(id=f'REQ-MSHR-{number:03d}')}, relation='verified_by',
            to=dict(id='ART-SVA'), anchors=[dict(anchorId=aid, role='check', order=0)],
            role='check', rationale='対応する assertion の候補。独立レビュー前。',
            scope=['default'], origin='manual'))

    for number, fragment in {
        2: 'request_line(0, 4, 1);  // full table, waiter slot available',
        3: 'request_line(0, 2, 0);  // waiter full, other entries free',
        9: 'request_line(0, 2, 0);  // responding line cannot merge',
    }.items():
        aid = anchor(f'ANC-DIRECTED-{number:02d}', 'ART-DIRECTED', fragment)
        write('traces', dict(base(f'TR-DIRECTED-{number:02d}', 'Trace'),
            **{'from': dict(id=f'VP-MSHR-{number:02d}', fieldId='ST-01')}, relation='realized_by',
            to=dict(id='ART-DIRECTED'), anchors=[dict(anchorId=aid, role='stimulus', order=0)],
            role='stimulus', rationale='指向試験の刺激候補。独立レビュー前。',
            scope=['default'], origin='manual'))

    for number, reqs in PATTERNS.items():
        row = re.search(rf'^\|VP-MSHR-{number:02d}\|([^|]+)\|([^|]+)\|', spec, re.M)
        if not row:
            raise ValueError('missing pattern ' + str(number))
        pattern, obligation = f'VP-MSHR-{number:02d}', f'OB-MSHR-{number:02d}'
        viewpoint = VIEWPOINT[number]
        req_ids = [f'REQ-MSHR-{r:03d}' for r in reqs]
        obligations = []
        for i, req in enumerate(req_ids):
            obligations.append(obligation if i == 0 else f'{obligation}-{i + 1}')
            write('obligations', dict(base(obligations[-1], 'VerificationObligation'), requirementId=req,
                acceptanceId='AC-01', viewpoint=viewpoint, viewpointVersion=1, profileId='default',
                condition=row.group(1), applicability='applicable', reason='仕様表に基づくレビュー前の候補。',
                reviewId=None))
        write('patterns', dict(base(pattern, 'VerificationPattern', row.group(1)), requirements=req_ids,
            viewpoints=[viewpoint], profiles=['default'], method='simulation',
            preconditions=[dict(id='PRE-01', text='仕様表の前提条件を参照')],
            stimulus=[dict(id='ST-01', event='request/refill/response handshake', repeat=1, action=row.group(1))],
            expected=[dict(id='CP-01', stimulusRef='ST-01', timing='仕様の対象edge',
                           expected=row.group(2), observables=['req_ready', 'mem_valid', 'resp_valid'],
                           obligationRefs=obligations)]))
        for req in req_ids:
            write('traces', dict(base(f'TR-VP-{number:02d}-{req[-3:]}', 'Trace'), **{'from': dict(id=req)},
                relation='verified_by', to=dict(id=pattern), anchors=[], role='verification',
                rationale='仕様表に基づく未承認パタン候補。実行証跡は未登録。',
                scope=['default'], origin='manual'))


if __name__ == '__main__':
    main()

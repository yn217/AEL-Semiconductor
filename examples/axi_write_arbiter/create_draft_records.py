"""Create the AXI write arbiter's draft sidecar records from the checked-in sources.

Run only when intentionally regenerating the fixture. Existing named records
are overwritten. This script never edits RTL or specification sources.
All records are unreviewed candidates; none claims approval or a simulation result.
"""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SIDECAR = ROOT / '.sael'
FILES = {'ART-SPEC': ('spec', 'specs/axi_write_arbiter.md'),
         'ART-RTL': ('rtl', 'rtl/axi_write_arbiter.sv'),
         'ART-SVA': ('sva', 'verif/axi_write_arbiter_sva.sv'),
         'ART-TEST': ('test', 'verif/axi_write_arbiter_smoke_tb.sv')}

RTL = {
    1: ["grant_valid = rst_n && (state == IDLE)", "s_awready[grant] = 1'b1;", "wire aw_in_hs =",
        "owner <= grant;", "aw_id <= s_awid[grant];"],
    2: ["assign m_awvalid =", "assign m_awid =", "wire aw_out_hs =", "state <= WRITE;"],
    3: ["wire w_open =", "assign m_wvalid =", "if (w_open) s_wready[owner] = m_wready;"],
    4: ["wire w_final =", "WRITE: if (w_final) state <= RESP;", "else if (w_hs) beats <= beats + 8'd1;"],
    5: ["wire b_open =", "if (b_open) s_bvalid[owner] = m_bvalid;", "assign m_bready =", "wire b_hs ="],
    6: ["rr_ptr <= ~owner;"],
    7: ["owner <= 1'b0;", "rr_ptr <= 1'b0;"]}
SVA = {1: ["a_aw_onehot0:", "a_aw_idle_only:", "a_aw_rr:"], 2: ["a_aw_hold:", "a_aw_payload:"],
       3: ["a_w_onehot0:", "a_w_after_aw:", "a_w_owner_only:", "a_w_payload:",
           "a_w_owner_exact:", "a_w_after_aw_sent:"], 4: ["a_w_hold:", "a_no_w_after_final:"],
       5: ["a_b_owner_only:", "a_b_payload:", "a_b_ready_owner:", "a_b_hold:", "a_b_hold_1:",
           "a_b_owner_exact:", "a_b_after_w:"], 6: ["a_aw_rr:", "a_rr:"], 7: ["a_reset_quiet:"]}
# Primary requirement and viewpoint of each pattern in the specification table.
PATTERNS = {1: (1, 'CONC'), 2: (2, 'CONC'), 3: (3, 'CONC'), 4: (3, 'CONC'), 5: (4, 'BND'),
            6: (5, 'BND'), 7: (5, 'FUNC'), 8: (7, 'RST'), 9: (4, 'BND'), 10: (4, 'BND')}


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

    def trace(id, req, artifact, anchors, relation):
        role = 'implementation' if relation == 'implemented_by' else 'check'
        write('traces', dict(base(id, 'Trace'), **{'from': dict(id=req)}, relation=relation,
            to=dict(id=artifact), anchors=[dict(anchorId=a, role=role, order=i) for i, a in enumerate(anchors)],
            role=role, rationale='原文の対応範囲の候補。要求全体の充足は未承認。',
            scope=['default'], origin='manual'))

    spec = texts['ART-SPEC']
    for n in range(1, 8):
        suffix = f'{n:03d}'
        match = re.search(rf'^### REQ-AWA-{suffix} ([^\n]+)\n([^\n]+)', spec, re.M)
        if not match:
            raise ValueError('missing requirement ' + suffix)
        req = 'REQ-AWA-' + suffix
        source = anchor('ANC-SPEC-' + suffix, 'ART-SPEC', match.group())
        write('requirements', dict(base(req, 'Requirement', match.group(1)), authority='source_document',
            sourceAnchors=[source], parent=None, verificationScope='leaf', statement=match.group(2),
            applicability=dict(profiles=['default'], condition='ID_W=4 ADDR_W=32 DATA_W=32'),
            requiredRelations=['implemented_by', 'verified_by'],
            acceptance=[dict(id='AC-01', condition='仕様本文の条件', expected=match.group(2),
                timing='clkのposedgeのpre/postと仕様本文を参照', observables=['仕様本文の信号'], exceptions=[])]))
        for artifact, fragments, relation, prefix in (('ART-RTL', RTL[n], 'implemented_by', 'RTL'),
                                                       ('ART-SVA', SVA[n], 'verified_by', 'SVA')):
            ids = []
            for i, fragment in enumerate(fragments):
                text = texts[artifact]
                if text.count(fragment) != 1:
                    raise ValueError(f'{req}: {fragment}')
                start = text.index(fragment)
                end = text.index(';', start) + 1 if artifact == 'ART-SVA' else text.index('\n', start)
                ids.append(anchor(f'ANC-{prefix}-{suffix}-{i+1}', artifact, text[start:end]))
            trace(f'TR-{prefix}-{suffix}', req, artifact, ids, relation)

    for number, (n, viewpoint) in PATTERNS.items():
        row = re.search(rf'^\|VP-AWA-{number:02d}\|([^|]+)\|([^|]+)\|', spec, re.M)
        if not row:
            raise ValueError(f'missing pattern {number}')
        req = f'REQ-AWA-{n:03d}'
        pattern, obligation = f'VP-AWA-{number:02d}', f'OB-AWA-{number:02d}'
        write('obligations', dict(base(obligation, 'VerificationObligation'), requirementId=req,
            acceptanceId='AC-01', viewpoint=viewpoint, viewpointVersion=1, profileId='default',
            condition=row.group(1), applicability='applicable', reason='仕様表に基づくレビュー前の候補。', reviewId=None))
        write('patterns', dict(base(pattern, 'VerificationPattern', row.group(1)), requirements=[req],
            viewpoints=[viewpoint], profiles=['default'], method='simulation',
            preconditions=[dict(id='PRE-01', text='仕様表の前提条件を参照')],
            stimulus=[dict(id='ST-01', event='clkのposedge列', repeat=1, action=row.group(1))],
            expected=[dict(id='CP-01', stimulusRef='ST-01', timing='仕様の対象edgeのpre/post',
                           expected=row.group(2), observables=['handshake信号'], obligationRefs=[obligation])]))
        write('traces', dict(base(f'TR-VP-{number:02d}', 'Trace'), **{'from': dict(id=req)},
            relation='verified_by', to=dict(id=pattern), anchors=[], role='verification',
            rationale='仕様表に基づく未承認パタン候補。', scope=['default'], origin='manual'))

    # VP-AWA-07 ("交互選択") is the specification's only check of the pointer update in REQ-AWA-006.
    write('traces', dict(base('TR-VP-07-006', 'Trace'), **{'from': dict(id='REQ-AWA-006')},
        relation='verified_by', to=dict(id='VP-AWA-07'), anchors=[], role='verification',
        rationale='仕様表の「交互選択」に基づく未承認パタン候補。', scope=['default'], origin='manual'))

    aid = anchor('ANC-TEST-08', 'ART-TEST', 'reset_in_phase(which);')
    write('traces', dict(base('TR-TEST-08', 'Trace'), **{'from': dict(id='VP-AWA-08', fieldId='ST-01')},
        relation='realized_by', to=dict(id='ART-TEST'),
        anchors=[dict(anchorId=aid, role='stimulus', order=0)], role='stimulus',
        rationale='AW_PENDING/WRITE/RESP各相でのreset刺激の一部。未実行・独立レビュー前。',
        scope=['default'], origin='manual'))


if __name__ == '__main__':
    main()

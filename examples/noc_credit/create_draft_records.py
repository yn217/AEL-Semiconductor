"""Create the NoC credit fixture's draft sidecar records from the checked-in sources.

Run only when intentionally regenerating the fixture. Existing named records
are overwritten. This script never edits RTL or specification sources.
"""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SIDECAR = ROOT / '.sael'
FILES = {'ART-SPEC': ('spec', 'specs/noc_credit.md'),
         'ART-RTL-TOP': ('rtl', 'rtl/noc_credit.sv'),
         'ART-RTL-ARB': ('rtl', 'rtl/noc_vc_arbiter.sv'),
         'ART-RTL-OWNER': ('rtl', 'rtl/noc_packet_owner.sv'),
         'ART-RTL-CREDIT': ('rtl', 'rtl/noc_credit_counter.sv'),
         'ART-TEST': ('test', 'verif/noc_credit_smoke_tb.sv'),
         'ART-SVA-NOC': ('sva', 'verif/noc_credit_sva.sv')}

# requirement number -> [(artifact, fragment)]; single-line fragments extend to the line end.
RTL = {
    1: [('ART-RTL-CREDIT', "if (!rst_n) credit <= CR_W'(C);"),
        ('ART-RTL-OWNER', 'owner_src <= \'0;')],
    2: [('ART-RTL-CREDIT', 'wire underflow ='), ('ART-RTL-CREDIT', 'wire overflow ='),
        ('ART-RTL-CREDIT', "if (sent && !returned) credit <= credit - 1'b1;"),
        ('ART-RTL-CREDIT', "else if (returned && !sent) credit <= credit + 1'b1;"),
        ('ART-RTL-TOP', ".clk, .rst_n, .sent(accept && out_vc == 1'(v)), .returned(credit_return[v]),")],
    3: [('ART-RTL-TOP', 'assign eligible[s] ='), ('ART-RTL-ARB', 'assign arb_valid ='),
        ('ART-RTL-ARB', 'assign arb_src = pend_valid ? pend_src : pick;')],
    4: [('ART-RTL-OWNER', "owner_valid <= 1'b1;"),
        ('ART-RTL-TOP', 'assign cur_src = owner_valid ? owner_src : arb_src;'),
        ('ART-RTL-TOP', 'assign out_valid = rst_n && (owner_valid ?')],
    5: [('ART-RTL-OWNER', "assign packet_done = accept && (accept_type == 2'd2 || accept_type == 2'd3);"),
        ('ART-RTL-OWNER', "end else if (accept_type == 2'd2) begin\n        owner_valid <= 1'b0;"),
        ('ART-RTL-ARB', "if (packet_done) rr <= done_src + 2'd1;")],
    6: [('ART-RTL-TOP', "assign pop[s] = accept && cur_src == 2'(s);"),
        ('ART-RTL-ARB', 'if (!owner_valid && out_valid && !out_ready) begin')],
    7: [],
}

# VP number -> (requirements, viewpoint, bench fragment realizing the pattern)
PATTERNS = {
    1: (['REQ-NOC-001'], 'RST', 'else cov_reset_mid++;'),
    2: (['REQ-NOC-002'], 'BND', 'if (waiting) cov_exhaust++;'),
    3: (['REQ-NOC-002'], 'CONC', 'if (waiting && credit_return[v]) cov_zero_return++;'),
    4: (['REQ-NOC-002'], 'CONC', "if (accept && out_vc == 1'(v) && credit_return[v]) cov_same_vc++;"),
    5: (['REQ-NOC-002'], 'FUNC',
        "if (accept && out_vc == 1'(v) && credit_return[1 - v] && !credit_return[v]) cov_cross_vc++;"),
    6: (['REQ-NOC-003', 'REQ-NOC-006'], 'ARB',
        'if (out_valid && !out_ready && !o_owner_valid && cands > 1) cov_hold_contest++;'),
    7: (['REQ-NOC-004'], 'ARB', 'cov_owner_wait++;'),
    8: (['REQ-NOC-004', 'REQ-NOC-005', 'REQ-NOC-006'], 'ARB',
        'if (out_valid && out_type == TAIL && !out_ready) cov_tail_stall++;'),
    9: (['REQ-NOC-005'], 'ARB',
        'if (prev_tail && src != prev_tail_src && (out_type == HEAD || out_type == SINGLE)) cov_next_after_tail++;'),
    10: (['REQ-NOC-004'], 'ARB', 'if (!o_owner_valid && cands > 1 && out_type == SINGLE) cov_single_contest++;'),
    11: (['REQ-NOC-002'], 'ERR', 'inject_bad_return = 1;'),
}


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

    def anchor(id, artifact, fragment, to_eol=True):
        text = texts[artifact]
        if text.count(fragment) != 1:
            raise ValueError(f'{id}: fragment is not unique: {fragment}')
        offset = text.index(fragment)
        end = offset + len(fragment)
        if to_eol:
            nl = text.find('\n', end)
            end = len(text) if nl < 0 else nl
        a, b = coordinate(text, offset), coordinate(text, end)
        span = dict(startLine=a[0], startColumn=a[1], endLine=b[0], endColumn=b[1])
        write('anchors', dict(base(id, 'Anchor'), artifact=artifact, anchorKind='range',
                              locator=dict(type='range', textHash=digest(text[offset:end].encode())),
                              snapshot=dict(contentHash=hashes[artifact], span=span)))
        return id

    spec = texts['ART-SPEC']
    for n in range(1, 8):
        suffix = f'{n:03d}'
        match = re.search(rf'^### REQ-NOC-{suffix} ([^\n]+)\n([^\n]+)', spec, re.M)
        if not match:
            raise ValueError('missing requirement ' + suffix)
        req = 'REQ-NOC-' + suffix
        source = anchor('ANC-SPEC-' + suffix, 'ART-SPEC', match.group(), to_eol=False)
        relations = ['implemented_by'] + (['verified_by'] if any(req in p[0] for p in PATTERNS.values()) else [])
        write('requirements', dict(base(req, 'Requirement', match.group(1)), authority='source_document',
            sourceAnchors=[source], parent=None, verificationScope='leaf', statement=match.group(2),
            applicability=dict(profiles=['default'], condition='C=4 FIFO_DEPTH=4'),
            requiredRelations=relations,
            acceptance=[dict(id='AC-01', condition='仕様本文の条件', expected=match.group(2),
                timing='clock edgeと仕様本文を参照', observables=['仕様本文の信号'], exceptions=[])]))
        by_artifact = {}
        for i, (artifact, fragment) in enumerate(RTL[n]):
            by_artifact.setdefault(artifact, []).append(anchor(f'ANC-RTL-{suffix}-{i+1}', artifact, fragment))
        for artifact, ids in by_artifact.items():
            tid = f'TR-RTL-{suffix}-' + artifact.rsplit('-', 1)[1]
            write('traces', dict(base(tid, 'Trace'), **{'from': dict(id=req)}, relation='implemented_by',
                to=dict(id=artifact),
                anchors=[dict(anchorId=a, role='implementation', order=i) for i, a in enumerate(ids)],
                role='implementation', rationale='原文の対応範囲の候補。要求全体の充足は未承認。',
                scope=['default'], origin='manual'))

    for number, (reqs, viewpoint, fragment) in PATTERNS.items():
        row = re.search(rf'^\|VP-NOC-{number:02d}\|([^|]+)\|([^|]+)\|', spec, re.M)
        if not row:
            raise ValueError('missing pattern')
        pattern = f'VP-NOC-{number:02d}'
        obligations = []
        for k, req in enumerate(reqs):
            obligation = f'OB-NOC-{number:02d}' + (f'-{req[-3:]}' if k else '')
            obligations.append(obligation)
            write('obligations', dict(base(obligation, 'VerificationObligation'), requirementId=req,
                acceptanceId='AC-01', viewpoint=viewpoint, viewpointVersion=1, profileId='default',
                condition=row.group(1), applicability='applicable', reason='仕様表に基づくレビュー前の候補。', reviewId=None))
        write('patterns', dict(base(pattern, 'VerificationPattern', row.group(1)), requirements=reqs,
            viewpoints=[viewpoint], profiles=['default'], method='simulation',
            preconditions=[dict(id='PRE-01', text='仕様表の前提条件を参照')],
            stimulus=[dict(id='ST-01', event='clock edge', repeat=1, action=row.group(1))],
            expected=[dict(id='CP-01', stimulusRef='ST-01', timing='仕様の対象edge',
                           expected=row.group(2), observables=['out_valid', 'credit_violation'],
                           obligationRefs=obligations)]))
        for req in reqs:
            write('traces', dict(base(f'TR-VP-{number:02d}-{req[-3:]}', 'Trace'), **{'from': dict(id=req)},
                relation='verified_by', to=dict(id=pattern), anchors=[], role='verification',
                rationale='仕様表に基づく未承認パタン候補。', scope=['default'], origin='manual'))
        aid = anchor(f'ANC-TEST-{number:02d}', 'ART-TEST', fragment)
        write('traces', dict(base(f'TR-TEST-{number:02d}', 'Trace'),
            **{'from': dict(id=pattern, fieldId='ST-01')}, relation='realized_by', to=dict(id='ART-TEST'),
            anchors=[dict(anchorId=aid, role='stimulus', order=0)], role='stimulus',
            rationale='smoke benchの該当判定・被覆箇所。独立gold/レビュー前。', scope=['default'], origin='manual'))


    # SVA ranges are candidate links. They do not represent execution results.
    sva_fragments = {
        2: ['a_update: assert property', 'credit[v] == ledger[v]',
            'a_send_needs_ledger_credit: assert property'],
        4: ['a_owner_set: assert property', 'a_owner_keep: assert property'],
        5: ['a_release: assert property', '$fell(owner_valid) |-> $past(accept'],
    }
    for req_no, fragments in sva_fragments.items():
        suffix = f'{req_no:03d}'
        ids = [anchor(f'ANC-SVA-{suffix}-{i+1}', 'ART-SVA-NOC', fragment)
               for i, fragment in enumerate(fragments)]
        write('traces', dict(base(f'TR-SVA-{suffix}-{suffix}-1', 'Trace'),
            **{'from': dict(id='REQ-NOC-' + suffix)}, relation='verified_by',
            to=dict(id='ART-SVA-NOC'),
            anchors=[dict(anchorId=a, role='verification', order=i) for i, a in enumerate(ids)],
            role='verification', rationale='SVAの対応範囲の候補。実行と要求全体の充足は未確認。',
            scope=['default'], origin='manual'))


if __name__ == '__main__':
    main()

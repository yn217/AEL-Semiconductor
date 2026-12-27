"""Create the async FIFO's draft sidecar records from the checked-in sources.

Run only when intentionally regenerating the fixture. Existing named records
are overwritten. This script never edits RTL or specification sources.
"""
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
SIDECAR = ROOT / '.sael'
FILES = {'ART-SPEC': ('spec', 'specs/async_fifo.md'),
         'ART-RTL': ('rtl', 'rtl/async_fifo.sv'),
         'ART-SVA': ('sva', 'verif/async_fifo_sva.sv'),
         'ART-TEST': ('test', 'verif/async_fifo_smoke_tb.sv')}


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

    rtl = [
        ['assign wr_accept =', 'assign rd_accept ='],
        ['wbin <= wbin +', 'wgray <= bin2gray(', 'rbin <= rbin +', 'rgray <= bin2gray('],
        ['wq1_rgray <= rgray;', 'wq2_rgray <= wq1_rgray;', 'rq1_wgray <= wgray;', 'rq2_wgray <= rq1_wgray;'],
        ['assign full =', 'assign empty ='],
        ['mem[wbin[ADDR_W-1:0]] <= wr_data;', 'rd_valid <= rd_accept;', 'rd_data <= mem['],
        ['if (!arst_n) wrst_sync', 'if (!arst_n) rrst_sync'],
        ['assign wr_accept =', 'assign rd_accept =']]
    sva = [['a_write_accept:', 'a_read_accept:'], ['a_write_step:', 'a_read_step:', 'a_write_gray_step:', 'a_read_gray_step:'],
           ['a_read_sync:', 'a_write_sync:'], ['a_full_flag:', 'a_empty_flag:'],
           ['a_read_valid:', 'a_read_data_hold:'], [], []]
    spec = texts['ART-SPEC']
    for n in range(1, 8):
        suffix = f'{n:03d}'
        match = re.search(rf'^### REQ-AF-{suffix} ([^\n]+)\n([^\n]+)', spec, re.M)
        if not match:
            raise ValueError('missing requirement ' + suffix)
        req = 'REQ-AF-' + suffix
        source = anchor('ANC-SPEC-' + suffix, 'ART-SPEC', match.group())
        write('requirements', dict(base(req, 'Requirement', match.group(1)), authority='source_document',
            sourceAnchors=[source], parent=None, verificationScope='leaf', statement=match.group(2),
            applicability=dict(profiles=['default'], condition='WIDTH=32 DEPTH=8'),
            requiredRelations=['implemented_by', 'verified_by'],
            acceptance=[dict(id='AC-01', condition='仕様本文の条件', expected=match.group(2),
                timing='各domainのedgeと仕様本文を参照', observables=['仕様本文の信号'], exceptions=[])]))
        for artifact, fragments, relation, prefix in (('ART-RTL', rtl[n-1], 'implemented_by', 'RTL'),
                                                       ('ART-SVA', sva[n-1], 'verified_by', 'SVA')):
            ids = []
            for i, fragment in enumerate(fragments):
                text = texts[artifact]
                if text.count(fragment) != 1:
                    raise ValueError(fragment)
                start = text.index(fragment)
                if artifact == 'ART-SVA':
                    end = text.index(';', start) + 1
                else:
                    end = text.index('\n', start)
                ids.append(anchor(f'ANC-{prefix}-{suffix}-{i+1}', artifact, text[start:end]))
            if ids:
                trace(f'TR-{prefix}-{suffix}', req, artifact, ids, relation)

    # The source table provides each condition and expected result. The
    # requirement and viewpoint mapping is a draft choice for review.
    patterns = {1: ('REQ-AF-004', 'BND', 'simulation'), 2: ('REQ-AF-004', 'BND', 'simulation'),
                3: ('REQ-AF-002', 'CDC', 'simulation'), 4: ('REQ-AF-007', 'CLK', 'simulation'),
                5: ('REQ-AF-007', 'CLK', 'simulation'), 6: ('REQ-AF-006', 'RST', 'simulation'),
                7: ('REQ-AF-003', 'CDC', 'static'), 8: ('REQ-AF-003', 'CDC', 'inspection')}
    for number, (req, viewpoint, method) in patterns.items():
        row = re.search(rf'^\|VP-AF-{number:02d}\|([^|]+)\|([^|]+)\|', spec, re.M)
        if not row:
            raise ValueError('missing pattern')
        pattern, obligation = f'VP-AF-{number:02d}', f'OB-AF-{number:02d}'
        write('obligations', dict(base(obligation, 'VerificationObligation'), requirementId=req,
            acceptanceId='AC-01', viewpoint=viewpoint, viewpointVersion=1, profileId='default',
            condition=row.group(1), applicability='applicable', reason='仕様表に基づくレビュー前の候補。', reviewId=None))
        write('patterns', dict(base(pattern, 'VerificationPattern', row.group(1)), requirements=[req],
            viewpoints=[viewpoint], profiles=['default'], method=method,
            preconditions=[dict(id='PRE-01', text='仕様表の前提条件を参照')],
            stimulus=[dict(id='ST-01', event='各domainのedge', repeat=1, action=row.group(1))],
            expected=[dict(id='CP-01', stimulusRef='ST-01', timing='仕様の対象edgeと再開後',
                           expected=row.group(2), observables=['full', 'empty'], obligationRefs=[obligation])]))
        tid = f'TR-VP-{number:02d}'
        write('traces', dict(base(tid, 'Trace'), **{'from': dict(id=req)}, relation='verified_by',
            to=dict(id=pattern), anchors=[], role='verification', rationale='仕様表に基づく未承認パタン候補。',
            scope=['default'], origin='manual'))
        stimulus = {1: 'write_pct = 100; read_pct = 20;', 2: 'write_pct = 15; read_pct = 100;',
                    3: 'write_pct = 60; read_pct = 60;',
                    4: '@(negedge rclk); r_run = 0; stopped_count = reads;',
                    5: '@(negedge wclk); w_run = 0; stopped_count = writes;',
                    6: '#2 arst_n = 0;'}.get(number)
        if stimulus:
            aid = anchor(f'ANC-TEST-{number:02d}', 'ART-TEST', stimulus)
            write('traces', dict(base(f'TR-TEST-{number:02d}', 'Trace'),
                **{'from': dict(id=pattern, fieldId='ST-01')}, relation='realized_by', to=dict(id='ART-TEST'),
                anchors=[dict(anchorId=aid, role='stimulus', order=0)], role='stimulus',
                rationale='シミュレーション刺激の一部。独立レビュー前。', scope=['default'], origin='manual'))


if __name__ == '__main__':
    main()

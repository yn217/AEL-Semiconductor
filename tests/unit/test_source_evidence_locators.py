import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_evidence_links import ROLES, build_ledger, inspect_link
from source_evidence_store import EvidenceStore, PreviewMismatch, VersionConflict, preview_edit

DOC = {'sourceId': 'SRC-1', 'digest': 'd1', 'text': 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'[:50], 'occurrences': ['OCC-1'],
       'pages': {1: dict(width=600, height=800, coordinateSystem='PDF_BOTTOM_LEFT')},
       'assets': {'IMG-1': dict(digest='a1', width=100, height=50, coordinateSystem='PIXEL_TOP_LEFT')},
       'tables': {'T1': dict(rows=3, cols=2, headerRefs={'H0', 'H1'}, footnoteRefs={'FN1'})},
       'paths': {'/w:body/w:tbl[1]/w:tr[2]'},
       'elements': {'CSR_FIELD': {'CTRL.EN': dict(width=4)}, 'FSM_TRANSITION': {'IDLE->RUN': {}},
                    'WAVEFORM_EVENT': {'wr_en@rise': {}}}}
MAN = {'documents': {'REV-A': DOC}}
REQS = {'R1': dict(revision=1, fields={'/effect': dict(origin='EXPLICIT'), '/condition': dict(origin='EXPLICIT')})}


def L(lid, locator, field='/effect', role='PRIMARY', **kw):
    return dict(linkId=lid, requirementDraftId='R1', requirementRevision=1, fieldPath=field, sourceId='SRC-1',
                occurrenceId='OCC-1', documentRevisionId='REV-A', locator=locator, quote='', role=role,
                sourceDigest='d1') | kw


def check(locator, **kw):
    return inspect_link(L('X', locator, **kw), MAN, REQS)


PDF = dict(kind='PDF_BBOX', page=1, bbox=[10, 10, 100, 100], coordinateSystem='PDF_BOTTOM_LEFT')
FIG = dict(kind='FIGURE_REGION', assetId='IMG-1', assetDigest='a1', bbox=[0, 0, 50, 25], coordinateSystem='PIXEL_TOP_LEFT')
CELL = dict(kind='TABLE_CELL', tableId='T1', row=2, col=1, headerRefs=['H1'], footnoteRefs=['FN1'])


class LocatorTest(unittest.TestCase):
    def test_pdf_bbox_ok_and_errors(self):
        r = check(PDF)
        self.assertEqual((r['locationStatus'], r['quoteStatus']), ('VERIFIED', 'NOT_TEXT'))
        self.assertEqual(r['locatorRefs']['page'], 1)
        for patch, code in (({'page': 9}, 'L3_PAGE_MISSING'), ({'bbox': [0, 0, 700, 10]}, 'L3_BBOX_OUT_OF_RANGE'),
                            ({'bbox': [5, 5, 5, 9]}, 'L3_BBOX_MALFORMED'), ({'bbox': [0, 0, 1]}, 'L3_BBOX_MALFORMED'),
                            ({'bbox': [0, 0, float('nan'), 1]}, 'L3_BBOX_MALFORMED'),
                            ({'coordinateSystem': 'PIXEL_TOP_LEFT'}, 'L3_COORDINATE_SYSTEM_MISMATCH'),
                            ({'coordinateSystem': None}, 'L3_COORDINATE_SYSTEM_MISMATCH')):
            r = check(PDF | patch)
            self.assertEqual(r['locationStatus'], 'INVALID', patch)
            self.assertIn(code, r['diagnostics'])

    def test_figure_region_bbox_verified_but_not_recognized(self):
        r = check(FIG, semanticStatus='SUPPORTED')
        self.assertEqual((r['locationStatus'], r['recognitionStatus']), ('VERIFIED', 'UNRECOGNIZED'))
        self.assertEqual(r['locatorRefs']['assetDigest'], 'a1')
        self.assertIn('L2_ASSET_DIGEST_MISMATCH', check(FIG | {'assetDigest': 'zz'})['diagnostics'])
        self.assertIn('L3_ASSET_MISSING', check(FIG | {'assetId': 'NO'})['diagnostics'])
        self.assertIn('L3_BBOX_OUT_OF_RANGE', check(FIG | {'bbox': [0, 0, 101, 5]})['diagnostics'])

    def test_figure_bbox_never_makes_field_evidenced_and_creates_obligation(self):
        led = build_ledger([L('F1', FIG)], MAN, REQS, [])
        f = {x['fieldPath']: x for x in led['fields']}['/effect']
        self.assertEqual(f['status'], 'NON_TEXT_CANDIDATE_ONLY')
        self.assertEqual(f['nonTextCandidateLinkIds'], ['F1'])
        self.assertFalse(led['approvable']['R1'])
        ob = led['reviewObligations'][0]
        self.assertEqual(ob['obligationId'], 'L6-F1')
        self.assertIn('FIGURE_SEMANTICS_UNRECOGNIZED', ob['reasons'])

    def test_table_cell_header_footnote_refs_preserved(self):
        r = check(CELL)
        self.assertEqual(r['locationStatus'], 'VERIFIED')
        self.assertEqual(r['locatorRefs'], dict(tableId='T1', row=2, col=1, headerRefs=['H1'], footnoteRefs=['FN1']))
        self.assertIn('L3_TABLE_CELL_OUT_OF_RANGE', check(CELL | {'row': 3})['diagnostics'])
        self.assertIn('L3_TABLE_CELL_OUT_OF_RANGE', check(CELL | {'col': True})['diagnostics'])
        self.assertIn('L3_TABLE_HEADER_REF_UNKNOWN', check(CELL | {'headerRefs': ['H9']})['diagnostics'])
        self.assertIn('L3_TABLE_FOOTNOTE_REF_UNKNOWN', check(CELL | {'footnoteRefs': ['FN9']})['diagnostics'])
        self.assertIn('L3_TABLE_MISSING', check(CELL | {'tableId': 'T9'})['diagnostics'])

    def test_docx_path_and_elements(self):
        self.assertEqual(check(dict(kind='DOCX_PATH', path='/w:body/w:tbl[1]/w:tr[2]'))['locationStatus'], 'VERIFIED')
        self.assertIn('L3_DOCX_PATH_MISSING', check(dict(kind='DOCX_PATH', path='/nope'))['diagnostics'])
        csr = dict(kind='CSR_FIELD', elementId='CTRL.EN', bitRange=[0, 3])
        self.assertEqual(check(csr)['locationStatus'], 'VERIFIED')
        self.assertIn('L3_BIT_RANGE_INVALID', check(csr | {'bitRange': [2, 4]})['diagnostics'])
        self.assertIn('L3_BIT_RANGE_INVALID', check(csr | {'bitRange': [3, 1]})['diagnostics'])
        self.assertIn('L3_ELEMENT_MISSING', check(csr | {'elementId': 'X'})['diagnostics'])
        self.assertEqual(check(dict(kind='FSM_TRANSITION', elementId='IDLE->RUN'))['locationStatus'], 'VERIFIED')
        wf = dict(kind='WAVEFORM_EVENT', elementId='wr_en@rise', interval=[0, 5])
        self.assertEqual(check(wf)['locationStatus'], 'VERIFIED')
        self.assertIn('L3_INTERVAL_INVALID', check(wf | {'interval': [5, 0]})['diagnostics'])

    def test_missing_registry_or_unknown_kind_stays_unresolved(self):
        bare = {'documents': {'REV-A': {'sourceId': 'SRC-1', 'digest': 'd1', 'occurrences': ['OCC-1']}}}
        for loc in (PDF, FIG, CELL, dict(kind='DOCX_PATH', path='/a'), dict(kind='MYSTERY')):
            r = inspect_link(L('X', loc), bare, REQS)
            self.assertEqual(r['locationStatus'], 'UNRESOLVED')
            self.assertIn('L3_LOCATOR_KIND_UNCHECKED', r['diagnostics'])

    def test_l5_role_field_mismatch_candidate_only_when_configured(self):
        link = L('R', PDF, field='/condition', role='EFFECT')
        self.assertNotIn('L5_ROLE_FIELD_MISMATCH', inspect_link(link, MAN, REQS)['diagnostics'])
        led = build_ledger([link], MAN, REQS, [], role_field_map={'/condition': {'CONDITION', 'PRIMARY'}})
        self.assertIn('L5_ROLE_FIELD_MISMATCH', led['linkResults']['R']['diagnostics'])
        self.assertEqual(led['linkResults']['R']['locationStatus'], 'VERIFIED')
        self.assertIn('ROLE_FIELD_MISMATCH_CANDIDATE', led['reviewObligations'][0]['reasons'])
        self.assertTrue(led['l5Configured'])

    def test_l6_obligations_for_text_links_and_skips_context_and_invalid(self):
        span = dict(kind='TEXT_SPAN', start=0, end=5, offsetUnit='UNICODE_CODE_POINT')
        q = 'ABCDE'
        links = [L('T', span, quote=q), L('C', span, quote=q, role='CONTEXT'),
                 L('B', span | {'end': 999}, quote='x'),
                 L('S', span, quote=q, semanticStatus='SUPPORTED', reviewStatus='APPROVED', approvedBy='h')]
        led = build_ledger(links, MAN, REQS, [])
        ids = [o['linkId'] for o in led['reviewObligations']]
        self.assertEqual(ids, ['T'])
        self.assertEqual(led['reviewObligations'][0]['reasons'], ['QUOTE_MATCH_IS_NOT_SEMANTIC_SUPPORT'])

    def test_schema_matches_module_vocabulary(self):
        schema = json.loads((Path(__file__).resolve().parents[2] / 'contracts' / 'schemas'
                             / 'source-evidence-link-candidate.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(set(schema['properties']['role']['enum']), set(ROLES) | {'CONTEXT'})
        kinds = {o['properties']['kind'].get('const') for o in schema['$defs']['locator']['oneOf']}
        self.assertEqual(kinds - {None}, {'TEXT_SPAN', 'PDF_BBOX', 'FIGURE_REGION', 'TABLE_CELL', 'DOCX_PATH'})
        for req in schema['required']:
            self.assertIn(req, schema['properties'])


class StoreTest(unittest.TestCase):
    span = dict(kind='TEXT_SPAN', start=0, end=5, offsetUnit='UNICODE_CODE_POINT')

    def setUp(self):
        self.links = [L('E1', self.span, quote='ABCDE'), L('F1', FIG)]
        self.led = build_ledger(self.links, MAN, REQS, [])
        self.store = EvidenceStore()

    def test_commit_persists_links_diagnostics_obligations_and_history(self):
        v = self.store.commit(self.links, self.led, 'alice', 'import', 0)
        self.assertEqual((v, self.store.version()), (1, 1))
        self.assertEqual(len(self.store.links()), 2)
        self.assertEqual({o['obligationId'] for o in self.store.obligations()}, {'L6-E1', 'L6-F1'})
        h = self.store.history()
        self.assertEqual((h[0]['actor'], h[0]['diff']['added']), ('alice', ['E1', 'F1']))
        self.assertEqual(self.store.links_for_field('R1', '/effect'), ['E1', 'F1'])
        self.assertEqual(self.store.links_overlapping('REV-A', 'OCC-1', 2, 3, 10), ['E1'])

    def test_failed_commit_rolls_back_everything(self):
        self.store.commit(self.links, self.led, 'a', 'import', 0)
        edited = [dict(self.links[0], quote='ABCDE')]
        led = build_ledger(edited, MAN, REQS, [])
        led['reviewObligations'].append(led['reviewObligations'][0])
        with self.assertRaises(Exception):
            self.store.commit(edited, led, 'a', 'edit', 1, preview_edit(self.store.links(), edited)['digest'])
        self.assertEqual((self.store.version(), len(self.store.links()), len(self.store.history())), (1, 2, 1))

    def test_edit_needs_matching_preview_and_version(self):
        self.store.commit(self.links, self.led, 'a', 'import', 0)
        edited = [dict(self.links[0], role='EFFECT')]
        led = build_ledger(edited, MAN, REQS, [])
        pv = preview_edit(self.store.links(), edited)
        self.assertEqual((pv['removed'], pv['changed']['E1']['role']), (['F1'], ['PRIMARY', 'EFFECT']))
        self.assertEqual(self.store.version(), 1)
        self.assertEqual(len(self.store.links()), 2)
        with self.assertRaises(PreviewMismatch):
            self.store.commit(edited, led, 'a', 'edit', 1)
        with self.assertRaises(PreviewMismatch):
            self.store.commit(edited, led, 'a', 'edit', 1, 'stale')
        with self.assertRaises(VersionConflict):
            self.store.commit(edited, led, 'a', 'edit', 0, pv['digest'])
        self.assertEqual(self.store.commit(edited, led, 'a', 'edit', 1, pv['digest']), 2)
        self.assertEqual(len(self.store.history()), 2)
        self.assertEqual(len(self.store.links()), 1)

    def test_link_without_id_rejected(self):
        bad = [dict(self.links[0], linkId='')]
        with self.assertRaises(Exception):
            self.store.commit(bad, build_ledger(self.links, MAN, REQS, []), 'a', 'x', 0)
        self.assertEqual(self.store.version(), 0)


if __name__ == '__main__':
    unittest.main()

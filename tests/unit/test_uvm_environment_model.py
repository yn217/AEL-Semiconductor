import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from uvm_environment_model import check, load_candidate

DOC = {
    'staticClasses': [
        {'id': 'C1', 'qualifiedName': 'env_pkg::agent', 'baseClassRef': 'unknown', 'sourceAnchorRefs': ['A1'], 'roles': ['agent']},
        {'id': 'C2', 'qualifiedName': 'env_pkg::agent_x', 'baseClassRef': 'C1', 'sourceAnchorRefs': ['A2'], 'roles': []}],
    'constructionCandidates': [
        {'id': 'K1', 'pathSegments': ['env', 'a'], 'declaredClassRef': 'C1', 'parentRef': 'env', 'constructionAnchorRefs': ['A3'], 'quality': 'static'}],
    'runtimeComponents': [
        {'id': 'R1', 'runId': 'run1', 'pathSegments': ['env', 'a0'], 'declaredClassRef': 'C1', 'actualClassRef': 'C2',
         'parentRef': 'env', 'constructionAnchorRefs': ['A3'], 'quality': 'observed'},
        {'id': 'R2', 'runId': 'run1', 'pathSegments': ['env', 'a1'], 'declaredClassRef': 'C1', 'parentRef': 'env',
         'constructionAnchorRefs': ['A3'], 'quality': 'observed'}],
    'factoryOverrides': [{'requestedTypeRef': 'C1', 'replacementTypeRef': 'C2', 'registrationOrder': 0, 'sourceAnchors': ['A4']}],
    'configBindings': [{'fieldName': 'is_active', 'scopePattern': 'env.*', 'valueType': 'int', 'setAnchor': 'A5', 'getAnchor': 'A6'}],
    'tlmConnections': [{'fromPortRef': 'mon.ap', 'toPortRef': 'sb.exp', 'transactionTypeRef': 'tx', 'connectAnchor': 'A7', 'quality': 'static'}],
    'virtualInterfaces': [{'id': 'V1', 'typeEvidence': ['A8'], 'instanceBindingEvidence': [], 'configGetEvidence': []}],
}


def mutated(fn):
    doc = copy.deepcopy(DOC)
    fn(doc)
    return check(doc)


class UvmEnvironmentModelTest(unittest.TestCase):
    def test_factory_types_and_inheritance_cycles(self):
        self.assertTrue(mutated(lambda d: d['factoryOverrides'][0].update(replacementTypeRef='NOPE')))
        self.assertTrue(mutated(lambda d: d['staticClasses'][0].update(baseClassRef='C2')))
        doc = copy.deepcopy(DOC)
        doc['staticClasses'][0]['baseClassRef'] = 'EXTERNAL'
        self.assertIn('$.staticClasses[0].baseClassRef', load_candidate(doc)['unknown'])

    def test_runtime_identity_and_evidence_quality(self):
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][1].update(pathSegments=['env', 'a0'])))
        self.assertEqual(mutated(lambda d: d['runtimeComponents'][1].update(pathSegments=['env', 'a0'], runId='run2')), [])
        self.assertTrue(mutated(lambda d: d['constructionCandidates'][0].update(quality='observed')))
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(quality='static')))
        self.assertTrue(mutated(lambda d: d['tlmConnections'][0].update(quality='observed')))
        self.assertEqual(mutated(lambda d: d['tlmConnections'][0].update(quality='observed', observedRunRef='run1')), [])

    def test_valid_document_with_two_instances_of_one_class(self):
        self.assertEqual(check(DOC), [])
        self.assertEqual(check({}), [])

    def test_runtime_component_requires_run_id(self):
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].pop('runId')))

    def test_candidate_cannot_carry_run_id_or_be_listed_as_runtime(self):
        self.assertTrue(mutated(lambda d: d['constructionCandidates'][0].update(runId='run1')))
        self.assertTrue(mutated(lambda d: d['runtimeComponents'].append(d['constructionCandidates'][0])))

    def test_sets_do_not_share_ids(self):
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(id='K1')))

    def test_unresolved_class_refs_are_reported(self):
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(declaredClassRef='NOPE')))
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(actualClassRef='NOPE')))

    def test_required_fields_and_boundaries(self):
        self.assertTrue(mutated(lambda d: d['staticClasses'][0].pop('roles')))
        self.assertTrue(mutated(lambda d: d['staticClasses'][0].update(sourceAnchorRefs=[])))
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(pathSegments=[])))
        self.assertTrue(mutated(lambda d: d['factoryOverrides'][0].update(registrationOrder=-1)))
        self.assertTrue(mutated(lambda d: d['configBindings'][0].pop('getAnchor')))
        self.assertTrue(mutated(lambda d: d['tlmConnections'][0].pop('quality')))
        self.assertTrue(mutated(lambda d: d.update(extra=[])))

    def test_virtual_interface_evidence_kept_separate(self):
        self.assertTrue(mutated(lambda d: d['virtualInterfaces'][0].pop('configGetEvidence')))
        self.assertTrue(mutated(lambda d: d['virtualInterfaces'][0].update(evidence=['A8'])))

    def test_non_object_rejected(self):
        self.assertTrue(check([]))

    def test_quality_vocabulary_is_enforced(self):
        self.assertTrue(mutated(lambda d: d['runtimeComponents'][0].update(quality='confirmed')))
        self.assertTrue(mutated(lambda d: d['tlmConnections'][0].update(quality='')))
        self.assertEqual(mutated(lambda d: d['tlmConnections'][0].update(quality='unknown')), [])

    def test_unknown_values_are_reported_not_confirmed(self):
        result = load_candidate(DOC)
        self.assertTrue(result['ok'])
        self.assertEqual(result['unknown'], ['$.staticClasses[0].baseClassRef'])
        doc = copy.deepcopy(DOC)
        doc['tlmConnections'][0]['quality'] = 'unknown'
        self.assertIn('$.tlmConnections[0].quality', load_candidate(doc)['unknown'])

    def test_snapshot_and_profile_differences(self):
        doc = dict(copy.deepcopy(DOC), snapshotId='S1', profileId='P1')
        self.assertEqual(load_candidate(doc, snapshot_id='S1', profile_id='P1')['unknown'],
                         ['$.staticClasses[0].baseClassRef'])
        wrong = load_candidate(doc, snapshot_id='S2', profile_id='P2')
        self.assertFalse(wrong['ok'])
        self.assertEqual(len(wrong['errors']), 2)
        missing = load_candidate(DOC, snapshot_id='S1', profile_id='P1')
        self.assertTrue(missing['ok'])
        self.assertIn('$.snapshotId', missing['unknown'])
        self.assertIn('$.profileId', missing['unknown'])

    def test_loader_entry_delegates(self):
        import model_loader
        self.assertEqual(model_loader.load_uvm_environment_candidate(DOC), load_candidate(DOC))
        self.assertFalse(model_loader.load_uvm_environment_candidate({'staticClasses': 1})['ok'])


if __name__ == '__main__':
    unittest.main()

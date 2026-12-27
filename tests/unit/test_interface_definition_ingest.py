import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.interface_contract import from_candidate_records


class InterfaceDefinitionIngestTest(unittest.TestCase):
    def test_definition_and_channel_preserve_version_and_scope(self):
        common = dict(profileId='p', baseSnapshotId='s', revision=2, sourceAnchorRefs=['A'])
        definition = dict(common, kind='InterfaceDefinition', id='D', channelRefs=['C'], version='1')
        channel = dict(common, kind='Channel', id='C', outstandingLimit=None)
        model = from_candidate_records([definition, channel])
        self.assertEqual(model['definitions'][0]['channelRefs'], ['C'])
        self.assertEqual(model['channels'][0]['snapshot'], 's')
        self.assertIsNone(model['channels'][0]['outstandingLimit'])
        self.assertNotIn('snapshot', definition)

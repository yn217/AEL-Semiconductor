import unittest

from sael.core.semiconductor_ir import build_indexes


class IndexScaleTest(unittest.TestCase):
    def test_definition_ports_and_instance_ports(self):
        nodes = {}
        def node(id_, kind, **fields):
            nodes[id_] = dict(id=id_, kind=kind, origin={"sourceSpans": []}, **fields)
        node("D", "Definition")
        for i in range(4000):
            node(f"I{i}", "Instance", definitionRef="D")
        for i in range(32):
            node(f"P{i}", "Port", ownerRef="D")
        node("local", "Port", ownerRef="I2")
        index = build_indexes(nodes, [])
        self.assertEqual(len(index["definitionToInstances"]["D"]), 4000)
        self.assertEqual(len(index["instanceToPorts"]["I2"]), 33)
        self.assertEqual(len(index["instanceToPorts"]["I3"]), 32)
        self.assertNotIn("local", index["instanceToPorts"]["I3"])

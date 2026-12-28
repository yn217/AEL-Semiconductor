import unittest

from sael.source.model_loader import _instance_cycles


class InstanceCyclesTest(unittest.TestCase):
    def test_chain_and_cycle_dependents(self):
        instances = {'a': {'parentRef': 'b'}, 'b': {'parentRef': 'a'},
                     'c': {'parentRef': 'a'}, 'root': {}, 'leaf': {'parentRef': 'root'}}
        self.assertEqual(_instance_cycles(instances), {'a', 'b', 'c'})

    def test_long_chain_is_visited_once(self):
        class Counted(dict):
            reads = 0

            def __getitem__(self, key):
                self.reads += 1
                return super().__getitem__(key)

        chain = Counted({str(i): {'parentRef': str(i + 1)} for i in range(20000)})
        self.assertEqual(_instance_cycles(chain), set())
        self.assertEqual(chain.reads, len(chain))

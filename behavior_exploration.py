"""Compatibility module. Implementation lives in sael.combination.behavior_exploration. """
import sys
from sael.combination import behavior_exploration as _implementation

sys.modules[__name__] = _implementation

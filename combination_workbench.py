"""Compatibility module. Implementation lives in sael.combination.combination_workbench. """
import sys
from sael.combination import combination_workbench as _implementation

sys.modules[__name__] = _implementation

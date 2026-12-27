"""Compatibility module. Implementation lives in sael.analysis.address_space_exploration."""
import sys
from sael.analysis import address_space_exploration as _implementation

sys.modules[__name__] = _implementation

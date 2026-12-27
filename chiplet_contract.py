"""Compatibility module. Implementation lives in sael.core.chiplet_contract."""
import sys
from sael.core import chiplet_contract as _implementation

sys.modules[__name__] = _implementation
